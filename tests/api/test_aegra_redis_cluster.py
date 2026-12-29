"""Tests for the thin, opt-in Redis Cluster adapter for Aegra."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from apps.api.aegra import redis_cluster


class _FakeSSLConnection:
    pass


class _FakeRetry:
    def __init__(self, backoff: Any, retries: int) -> None:
        self.backoff = backoff
        self.retries = retries


class _FakeBackoff:
    def __init__(self, *, cap: float, base: float) -> None:
        self.cap = cap
        self.base = base


class _FakeConnectionError(Exception):
    pass


class _FakeTimeoutError(Exception):
    pass


def _fake_parse_url(url: str) -> dict[str, Any]:
    parsed = urlparse(url)
    result: dict[str, Any] = {
        "host": parsed.hostname,
        "port": parsed.port or 6379,
    }
    if parsed.username is not None:
        result["username"] = unquote(parsed.username)
    if parsed.password is not None:
        result["password"] = unquote(parsed.password)
    if parsed.path and parsed.path != "/":
        result["db"] = int(parsed.path.lstrip("/"))
    if parsed.scheme == "rediss":
        result["connection_class"] = _FakeSSLConnection
    for key, values in parse_qs(parsed.query).items():
        raw = values[-1]
        if key == "socket_timeout":
            result[key] = float(raw)
        elif key == "retry_on_timeout":
            result[key] = raw.lower() == "true"
        else:
            result[key] = raw
    return result


class _FakeClusterClient:
    def __init__(self, **kwargs: Any) -> None:
        self.kwargs = kwargs
        self.initialized = False
        self.pinged = False
        self.closed = False
        self.fail_on: str | None = None

    async def initialize(self) -> None:
        if self.fail_on == "initialize":
            raise RuntimeError("topology discovery failed")
        self.initialized = True

    async def ping(self) -> bool:
        if self.fail_on == "ping":
            raise RuntimeError("cluster ping failed")
        self.pinged = True
        return True

    async def aclose(self) -> None:
        self.closed = True


def _fake_settings(
    redis_url: str = "redis://agent:p%40ss%231@valkey-agent:6379/0",
) -> Any:
    return SimpleNamespace(
        redis=SimpleNamespace(
            REDIS_URL=redis_url,
            REDIS_MAX_CONNECTIONS=20,
            REDIS_HEALTH_CHECK_INTERVAL=30,
            REDIS_RETRY_ATTEMPTS=3,
        ),
        worker=SimpleNamespace(
            WORKER_COUNT=4,
            BLOCKING_SOCKET_TIMEOUT_SECONDS=35.0,
        ),
    )


def test_is_cluster_mode_values() -> None:
    assert redis_cluster.is_cluster_mode({}) is False
    assert redis_cluster.is_cluster_mode({"REDIS_CLUSTER_MODE": "false"}) is False
    assert redis_cluster.is_cluster_mode({"REDIS_CLUSTER_MODE": "0"}) is False
    for truthy in ("1", "true", "TRUE", "yes", " on "):
        assert redis_cluster.is_cluster_mode({"REDIS_CLUSTER_MODE": truthy}) is True


def test_parse_cluster_url_kwargs_ssl_and_db_validation() -> None:
    parsed = redis_cluster.parse_cluster_url_kwargs(
        "rediss://agent:p%40ss%23w%3Frd@cluster.local:6379/0",
        parse_url_fn=_fake_parse_url,
        ssl_connection_cls=_FakeSSLConnection,
    )
    assert parsed["host"] == "cluster.local"
    assert parsed["port"] == 6379
    assert parsed["username"] == "agent"
    assert parsed["password"] == "p@ss#w?rd"
    assert parsed["ssl"] is True
    assert "connection_class" not in parsed

    with pytest.raises(ValueError, match="database 0"):
        redis_cluster.parse_cluster_url_kwargs(
            "redis://cluster.local:6379/1",
            parse_url_fn=_fake_parse_url,
            ssl_connection_cls=_FakeSSLConnection,
        )


def test_build_cluster_clients_isolates_blocking_overrides() -> None:
    client, blocking = redis_cluster.build_cluster_clients(
        "rediss://agent:p%40ss%231@redis-cluster:6379/0?socket_timeout=2&retry_on_timeout=true",
        max_connections=25,
        blocking_max_connections=6,
        health_check_interval=30,
        retry_attempts=4,
        blocking_socket_timeout=45.0,
        cluster_cls=_FakeClusterClient,
        parse_url_fn=_fake_parse_url,
        ssl_connection_cls=_FakeSSLConnection,
        retry_cls=_FakeRetry,
        backoff_cls=_FakeBackoff,
        retry_errors=[_FakeConnectionError, _FakeTimeoutError],
    )

    assert client.kwargs["ssl"] is True
    assert client.kwargs["password"] == "p@ss#1"
    assert client.kwargs["max_connections"] == 25
    assert client.kwargs["decode_responses"] is True
    assert client.kwargs["retry"].retries == 4
    assert client.kwargs["retry_on_error"] == [_FakeConnectionError, _FakeTimeoutError]
    assert "retry_on_timeout" not in client.kwargs

    assert blocking.kwargs["ssl"] is True
    assert blocking.kwargs["max_connections"] == 6
    assert blocking.kwargs["socket_timeout"] == 45.0
    assert blocking.kwargs["retry"] is None
    assert blocking.kwargs["retry_on_error"] == []
    assert "retry_on_timeout" not in blocking.kwargs


def test_install_disabled_leaves_manager_untouched() -> None:
    class _Manager:
        def __init__(self) -> None:
            self._client = None

        async def initialize(self) -> None:
            self._client = "standalone"

    original = _Manager.initialize
    assert (
        redis_cluster.install_redis_cluster_adapter(env={}, manager_cls=_Manager)
        is False
    )
    assert _Manager.initialize is original
    assert redis_cluster.uninstall_redis_cluster_adapter(manager_cls=_Manager) is False


def test_install_initialize_idempotence_and_uninstall() -> None:
    class _Manager:
        def __init__(self) -> None:
            self._pool = "sentinel"
            self._blocking_pool = "sentinel"
            self._client = None
            self._blocking_client = None

        async def initialize(self) -> None:
            self._client = "standalone"

    created: list[_FakeClusterClient] = []

    def _builder(
        *args: Any, **kwargs: Any
    ) -> tuple[_FakeClusterClient, _FakeClusterClient]:
        c1, c2 = _FakeClusterClient(**kwargs), _FakeClusterClient(**kwargs)
        created.extend([c1, c2])
        return c1, c2

    original = _Manager.initialize
    assert (
        redis_cluster.install_redis_cluster_adapter(
            env={"REDIS_CLUSTER_MODE": "true"},
            manager_cls=_Manager,
            settings_provider=_fake_settings,
            client_builder=_builder,
        )
        is True
    )
    # Second call is idempotent and does not wrap twice.
    patched = _Manager.initialize
    assert (
        redis_cluster.install_redis_cluster_adapter(
            env={"REDIS_CLUSTER_MODE": "true"},
            manager_cls=_Manager,
            settings_provider=_fake_settings,
            client_builder=_builder,
        )
        is True
    )
    assert _Manager.initialize is patched

    mgr = _Manager()
    asyncio.run(mgr.initialize())
    assert mgr._pool is None
    assert mgr._blocking_pool is None
    assert mgr._client is created[0]
    assert mgr._blocking_client is created[1]
    assert created[0].initialized and created[0].pinged
    assert created[1].initialized

    # Repeat initialize() on an already initialized manager is a no-op.
    asyncio.run(mgr.initialize())
    assert len(created) == 2

    assert redis_cluster.uninstall_redis_cluster_adapter(manager_cls=_Manager) is True
    assert _Manager.initialize is original


def test_cluster_initialize_closes_clients_on_ping_failure() -> None:
    class _Manager:
        def __init__(self) -> None:
            self._pool = None
            self._blocking_pool = None
            self._client = None
            self._blocking_client = None

        async def initialize(self) -> None:
            pass

    created: list[_FakeClusterClient] = []

    def _builder(
        *args: Any, **kwargs: Any
    ) -> tuple[_FakeClusterClient, _FakeClusterClient]:
        c1, c2 = _FakeClusterClient(**kwargs), _FakeClusterClient(**kwargs)
        c1.fail_on = "ping"
        created.extend([c1, c2])
        return c1, c2

    redis_cluster.install_redis_cluster_adapter(
        env={"REDIS_CLUSTER_MODE": "1"},
        manager_cls=_Manager,
        settings_provider=_fake_settings,
        client_builder=_builder,
    )
    mgr = _Manager()
    with pytest.raises(RuntimeError, match="cluster ping failed"):
        asyncio.run(mgr.initialize())

    assert created[0].closed is True
    assert created[1].closed is True
    assert mgr._client is None
    assert mgr._blocking_client is None
