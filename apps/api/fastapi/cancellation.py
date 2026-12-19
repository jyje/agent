"""Interrupt durable Aegra operations while holding their PostgreSQL claim."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from fastapi import HTTPException

from apps.api.fastapi.run_state import TERMINAL, PostgresRuns, Snapshot

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from uuid import UUID

    from apps.api.fastapi.aegra_runtime import AegraRuntime
    from apps.api.fastapi.main import Run


async def cancel_operation(
    store: PostgresRuns, run_id: UUID, operation_id: UUID, owner: str
) -> Snapshot:
    """Accept repeated requests for the same operation, including after failover."""
    accepted = await store.request_cancel(run_id, operation_id, owner)
    deadline = asyncio.get_running_loop().time() + 10
    while True:
        saved = await store.get(run_id, owner=owner)
        if saved is None:
            raise HTTPException(404, "Run not found")
        if saved.snapshot.status in TERMINAL:
            return saved.snapshot
        if not accepted or saved.operation_id != operation_id:
            raise HTTPException(409, "Run changed before cancellation")
        if asyncio.get_running_loop().time() >= deadline:
            raise HTTPException(
                503,
                "Cancellation pending. Check the run again.",
                headers={"Retry-After": "1"},
            )
        await asyncio.sleep(0.1)


async def execute_operation(
    store: PostgresRuns,
    remote: AegraRuntime,
    run: Run,
    start: Callable[[], Awaitable[None]],
) -> None:
    """Only the replica holding the claim can dispatch or interrupt this operation."""
    operation_id = run.operation_id
    assert operation_id is not None

    async def requested() -> bool:
        return await store.cancellation_requested(run.snapshot.id, operation_id)

    if not await requested():
        worker = asyncio.ensure_future(start())
        try:
            while not worker.done():
                await asyncio.wait([worker], timeout=0.25)
                if (
                    not worker.done()
                    and run.remote_ready.is_set()
                    and await requested()
                ):
                    break
            if worker.done():
                await worker
                if run.snapshot.status != "running" or not await requested():
                    return
        finally:
            if not worker.done():
                worker.cancel()
                await asyncio.gather(worker, return_exceptions=True)

    # A previous claim holder may have died after dispatch but before linking the ID.
    if not run.remote_run_id:
        run.remote_run_id = await store.find_remote(operation_id)
    if run.remote_run_id:
        run.remote_ready.set()
        if not await remote.cancel(run):
            # Completion won the race. Reattach to the existing upstream ID
            # and publish its actual result through the normal execution path.
            await store.release_cancel(run.snapshot.id, operation_id)
            await start()
            return
    await run.update(status="cancelled", approval=None, reasoning_active=False)
