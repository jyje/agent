"""Durable SQLite checkpoint saver for direct-mode LangGraph pipelines and Deep Agents."""

from __future__ import annotations

import asyncio
import os
import random
import sqlite3
import threading
from collections.abc import AsyncIterator, Iterator, Sequence
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    WRITES_IDX_MAP,
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
    SerializerProtocol,
    get_checkpoint_id,
    get_checkpoint_metadata,
    writes_sort_key,
)


def open_private_sqlite(path: str | Path) -> sqlite3.Connection:
    target = str(path)
    if target != ":memory:":
        file_path = Path(target).expanduser()
        file_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name != "nt" and not file_path.exists():
            fd = os.open(file_path, os.O_CREAT | os.O_RDWR, 0o600)
            os.close(fd)
        target = str(file_path)
    conn = sqlite3.connect(target, check_same_thread=False, timeout=10.0)
    if target != ":memory:" and os.name != "nt":
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


class SqliteCheckpointSaver(BaseCheckpointSaver[str]):
    """Thread-safe SQLite checkpoint saver using LangGraph's typed serializer."""

    def __init__(
        self,
        connection: str | Path | sqlite3.Connection = ":memory:",
        *,
        lock: threading.RLock | None = None,
        serde: SerializerProtocol | None = None,
    ) -> None:
        super().__init__(serde=serde)
        self._owns_connection = not isinstance(connection, sqlite3.Connection)
        self._conn = (
            connection
            if isinstance(connection, sqlite3.Connection)
            else open_private_sqlite(connection)
        )
        self._lock = lock or threading.RLock()
        self._setup()

    def _setup(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS lg_checkpoints (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL,
                    checkpoint_id TEXT NOT NULL,
                    parent_checkpoint_id TEXT,
                    checkpoint_type TEXT NOT NULL,
                    checkpoint_blob BLOB NOT NULL,
                    metadata_type TEXT NOT NULL,
                    metadata_blob BLOB NOT NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
                );
                CREATE TABLE IF NOT EXISTS lg_blobs (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL,
                    channel TEXT NOT NULL,
                    version TEXT NOT NULL,
                    value_type TEXT NOT NULL,
                    value_blob BLOB NOT NULL,
                    PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
                );
                CREATE TABLE IF NOT EXISTS lg_writes (
                    thread_id TEXT NOT NULL,
                    checkpoint_ns TEXT NOT NULL,
                    checkpoint_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    idx INTEGER NOT NULL,
                    channel TEXT NOT NULL,
                    value_type TEXT NOT NULL,
                    value_blob BLOB NOT NULL,
                    task_path TEXT NOT NULL DEFAULT '',
                    PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
                );
                """
            )

    def close(self) -> None:
        if self._owns_connection:
            with self._lock:
                self._conn.close()

    def _load_blobs(
        self, thread_id: str, checkpoint_ns: str, versions: ChannelVersions
    ) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for channel, version in versions.items():
            row = self._conn.execute(
                """
                SELECT value_type, value_blob FROM lg_blobs
                WHERE thread_id = ? AND checkpoint_ns = ? AND channel = ? AND version = ?
                """,
                (thread_id, checkpoint_ns, channel, str(version)),
            ).fetchone()
            if row is None or row[0] == "empty":
                continue
            result[channel] = self.serde.loads_typed((row[0], bytes(row[1])))
        return result

    def _ordered_writes(
        self, thread_id: str, checkpoint_ns: str, checkpoint_id: str
    ) -> list[tuple[str, str, Any]]:
        rows = self._conn.execute(
            """
            SELECT task_id, idx, channel, value_type, value_blob, task_path
            FROM lg_writes
            WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
            """,
            (thread_id, checkpoint_ns, checkpoint_id),
        ).fetchall()
        ordered = sorted(rows, key=lambda r: writes_sort_key(r[5], r[0], r[1]))
        return [
            (task_id, channel, self.serde.loads_typed((vtype, bytes(vblob))))
            for task_id, _, channel, vtype, vblob, _ in ordered
        ]

    def _build_tuple(
        self,
        thread_id: str,
        checkpoint_ns: str,
        checkpoint_id: str,
        parent_checkpoint_id: str | None,
        cp_type: str,
        cp_blob: bytes,
        meta_type: str,
        meta_blob: bytes,
        requested_config: RunnableConfig | None = None,
    ) -> CheckpointTuple:
        checkpoint_: Checkpoint = self.serde.loads_typed((cp_type, bytes(cp_blob)))
        channel_values = self._load_blobs(
            thread_id, checkpoint_ns, checkpoint_.get("channel_versions", {})
        )
        pending_writes = self._ordered_writes(thread_id, checkpoint_ns, checkpoint_id)
        config = requested_config or {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint_id,
            }
        }
        parent_config = (
            {
                "configurable": {
                    "thread_id": thread_id,
                    "checkpoint_ns": checkpoint_ns,
                    "checkpoint_id": parent_checkpoint_id,
                }
            }
            if parent_checkpoint_id
            else None
        )
        return CheckpointTuple(
            config=config,
            checkpoint={**checkpoint_, "channel_values": channel_values},
            metadata=self.serde.loads_typed((meta_type, bytes(meta_blob))),
            pending_writes=pending_writes,
            parent_config=parent_config,
        )

    def get_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = get_checkpoint_id(config)
        with self._lock:
            if checkpoint_id:
                row = self._conn.execute(
                    """
                    SELECT checkpoint_id, parent_checkpoint_id, checkpoint_type, checkpoint_blob,
                           metadata_type, metadata_blob
                    FROM lg_checkpoints
                    WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
                    """,
                    (thread_id, checkpoint_ns, checkpoint_id),
                ).fetchone()
                if row is None:
                    return None
                return self._build_tuple(
                    thread_id, checkpoint_ns, *row, requested_config=config
                )
            row = self._conn.execute(
                """
                SELECT checkpoint_id, parent_checkpoint_id, checkpoint_type, checkpoint_blob,
                       metadata_type, metadata_blob
                FROM lg_checkpoints
                WHERE thread_id = ? AND checkpoint_ns = ?
                ORDER BY checkpoint_id DESC LIMIT 1
                """,
                (thread_id, checkpoint_ns),
            ).fetchone()
            if row is None:
                return None
            return self._build_tuple(thread_id, checkpoint_ns, *row)

    def list(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> Iterator[CheckpointTuple]:
        clauses: list[str] = []
        params: list[Any] = []
        if config is not None:
            clauses.append("thread_id = ?")
            params.append(str(config["configurable"]["thread_id"]))
            if (ns := config["configurable"].get("checkpoint_ns")) is not None:
                clauses.append("checkpoint_ns = ?")
                params.append(ns)
            if cp_id := get_checkpoint_id(config):
                clauses.append("checkpoint_id = ?")
                params.append(cp_id)
        if before and (before_id := get_checkpoint_id(before)):
            clauses.append("checkpoint_id < ?")
            params.append(before_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with self._lock:
            rows = self._conn.execute(
                f"""
                SELECT thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                       checkpoint_type, checkpoint_blob, metadata_type, metadata_blob
                FROM lg_checkpoints
                {where}
                ORDER BY checkpoint_id DESC
                """,
                params,
            ).fetchall()
            items: list[CheckpointTuple] = []
            remaining = limit
            for (
                t_id,
                cp_ns,
                cp_id,
                parent_id,
                cp_type,
                cp_blob,
                meta_type,
                meta_blob,
            ) in rows:
                metadata = self.serde.loads_typed((meta_type, bytes(meta_blob)))
                if filter and not all(
                    metadata.get(key) == value for key, value in filter.items()
                ):
                    continue
                if remaining is not None:
                    if remaining <= 0:
                        break
                    remaining -= 1
                items.append(
                    self._build_tuple(
                        t_id,
                        cp_ns,
                        cp_id,
                        parent_id,
                        cp_type,
                        cp_blob,
                        meta_type,
                        meta_blob,
                    )
                )
        yield from items

    def put(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        copied = checkpoint.copy()
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        values: dict[str, Any] = copied.pop("channel_values", {})  # type: ignore[misc]
        cp_type, cp_blob = self.serde.dumps_typed(copied)
        meta_type, meta_blob = self.serde.dumps_typed(
            get_checkpoint_metadata(config, metadata)
        )
        parent_id = config["configurable"].get("checkpoint_id")
        with self._lock, self._conn:
            for channel, version in new_versions.items():
                v_type, v_blob = (
                    self.serde.dumps_typed(values[channel])
                    if channel in values
                    else ("empty", b"")
                )
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO lg_blobs
                        (thread_id, checkpoint_ns, channel, version, value_type, value_blob)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (thread_id, checkpoint_ns, channel, str(version), v_type, v_blob),
                )
            self._conn.execute(
                """
                INSERT OR REPLACE INTO lg_checkpoints
                    (thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                     checkpoint_type, checkpoint_blob, metadata_type, metadata_blob)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    thread_id,
                    checkpoint_ns,
                    checkpoint["id"],
                    parent_id,
                    cp_type,
                    cp_blob,
                    meta_type,
                    meta_blob,
                ),
            )
        return {
            "configurable": {
                "thread_id": thread_id,
                "checkpoint_ns": checkpoint_ns,
                "checkpoint_id": checkpoint["id"],
            }
        }

    def put_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        thread_id = str(config["configurable"]["thread_id"])
        checkpoint_ns = config["configurable"].get("checkpoint_ns", "")
        checkpoint_id = str(config["configurable"]["checkpoint_id"])
        with self._lock, self._conn:
            for idx, (channel, value) in enumerate(writes):
                write_idx = WRITES_IDX_MAP.get(channel, idx)
                v_type, v_blob = self.serde.dumps_typed(value)
                verb = "INSERT OR IGNORE" if write_idx >= 0 else "INSERT OR REPLACE"
                self._conn.execute(
                    f"""
                    {verb} INTO lg_writes
                        (thread_id, checkpoint_ns, checkpoint_id, task_id, idx,
                         channel, value_type, value_blob, task_path)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        thread_id,
                        checkpoint_ns,
                        checkpoint_id,
                        task_id,
                        write_idx,
                        channel,
                        v_type,
                        v_blob,
                        task_path,
                    ),
                )

    def latest_checkpoint_id(self, thread_id: str, checkpoint_ns: str = "") -> str | None:
        with self._lock:
            row = self._conn.execute(
                """
                SELECT checkpoint_id FROM lg_checkpoints
                WHERE thread_id = ? AND checkpoint_ns = ?
                ORDER BY checkpoint_id DESC LIMIT 1
                """,
                (str(thread_id), checkpoint_ns),
            ).fetchone()
            return str(row[0]) if row else None

    def fork_thread(
        self,
        source_thread_id: str,
        target_thread_id: str,
        *,
        up_to_checkpoint_id: str | None = None,
    ) -> str | None:
        """Clone checkpoints, channel blobs, and writes into a new independent thread."""
        src = str(source_thread_id)
        dst = str(target_thread_id)
        with self._lock, self._conn:
            rows = self._conn.execute(
                """
                SELECT checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                       checkpoint_type, checkpoint_blob, metadata_type, metadata_blob
                FROM lg_checkpoints
                WHERE thread_id = ?
                ORDER BY checkpoint_id ASC
                """,
                (src,),
            ).fetchall()
            if not rows:
                return None

            allowed: set[tuple[str, str]] | None = None
            if up_to_checkpoint_id:
                by_key = {(ns, cid): parent for ns, cid, parent, *_ in rows}
                allowed = set()
                cursor: str | None = up_to_checkpoint_id
                while cursor and ("", cursor) in by_key and ("", cursor) not in allowed:
                    allowed.add(("", cursor))
                    cursor = by_key[("", cursor)]
                if not allowed:
                    allowed = {(ns, cid) for ns, cid, *_ in rows if cid <= up_to_checkpoint_id}

            selected_rows = [
                row for row in rows if allowed is None or (row[0], row[1]) in allowed
            ]
            if not selected_rows:
                return None

            for ns, cid, parent, c_type, c_blob, m_type, m_blob in selected_rows:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO lg_checkpoints (
                        thread_id, checkpoint_ns, checkpoint_id, parent_checkpoint_id,
                        checkpoint_type, checkpoint_blob, metadata_type, metadata_blob
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (dst, ns, cid, parent, c_type, c_blob, m_type, m_blob),
                )

            self._conn.execute(
                """
                INSERT OR REPLACE INTO lg_blobs (
                    thread_id, checkpoint_ns, channel, version, value_type, value_blob
                )
                SELECT ?, checkpoint_ns, channel, version, value_type, value_blob
                FROM lg_blobs WHERE thread_id = ?
                """,
                (dst, src),
            )

            for ns, cid, *_ in selected_rows:
                self._conn.execute(
                    """
                    INSERT OR REPLACE INTO lg_writes (
                        thread_id, checkpoint_ns, checkpoint_id, task_id, idx,
                        channel, value_type, value_blob, task_path
                    )
                    SELECT ?, checkpoint_ns, checkpoint_id, task_id, idx,
                           channel, value_type, value_blob, task_path
                    FROM lg_writes
                    WHERE thread_id = ? AND checkpoint_ns = ? AND checkpoint_id = ?
                    """,
                    (dst, src, ns, cid),
                )

            root_ids = [cid for ns, cid, *_ in selected_rows if ns == ""]
            return root_ids[-1] if root_ids else selected_rows[-1][1]

    def delete_thread(self, thread_id: str) -> None:
        tid = str(thread_id)
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM lg_writes WHERE thread_id = ?", (tid,))
            self._conn.execute("DELETE FROM lg_blobs WHERE thread_id = ?", (tid,))
            self._conn.execute("DELETE FROM lg_checkpoints WHERE thread_id = ?", (tid,))

    async def alatest_checkpoint_id(
        self, thread_id: str, checkpoint_ns: str = ""
    ) -> str | None:
        return await asyncio.to_thread(self.latest_checkpoint_id, thread_id, checkpoint_ns)

    async def afork_thread(
        self,
        source_thread_id: str,
        target_thread_id: str,
        *,
        up_to_checkpoint_id: str | None = None,
    ) -> str | None:
        return await asyncio.to_thread(
            self.fork_thread,
            source_thread_id,
            target_thread_id,
            up_to_checkpoint_id=up_to_checkpoint_id,
        )

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        items = await asyncio.to_thread(
            lambda: list(self.list(config, filter=filter, before=before, limit=limit))
        )
        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await asyncio.to_thread(
            self.put, config, checkpoint, metadata, new_versions
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await asyncio.to_thread(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self.delete_thread, thread_id)

    def get_next_version(self, current: str | int | None, channel: None) -> str:
        if current is None:
            current_v = 0
        elif isinstance(current, int):
            current_v = current
        else:
            current_v = int(str(current).split(".")[0])
        return f"{current_v + 1:032}.{random.random():016}"
