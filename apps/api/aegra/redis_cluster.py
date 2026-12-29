"""Thin, opt-in Redis Cluster adapter for upstream Aegra (aegra-api 0.13.x).

Upstream ``aegra-api==0.13.3`` constructs standalone ``redis.asyncio.Redis``
clients via ``ConnectionPool.from_url`` inside ``aegra_api.core.redis_manager``.
That rejects Redis Cluster deployments (``MOVED`` redirects and ``CROSSSLOT``
errors from ``MULTI``/``EXEC`` pipelines).

This module isolates all cluster-mode behavior into a single removable layer:

- Controlled exclusively by ``REDIS_CLUSTER_MODE`` (default: disabled).
- Leaves standalone and Sentinel deployments completely untouched when disabled.
- Patches only ``RedisManager.initialize`` on the global ``redis_manager`` so
  ``get_client()`` and ``get_blocking_client()`` return ``RedisCluster``
  instances. Downstream broker, worker, and reaper modules stay unmodified
  because ``RedisCluster.pipeline()`` uses non-transactional slot-routed
  pipelining by default.
- Remove this file and the single ``install_redis_cluster_adapter()`` call in
  ``custom_routes.py`` once upstream Aegra ships native Redis Cluster support.
"""

from __future__ import annotations

import importlib
import logging
import os
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

_TRUTHY = frozenset({"1", "true", "yes", "on"})
_ORIG_ATTR = "_jyje_original_initialize"


def is_cluster_mode(env: Mapping[str, str] | None = None) -> bool:
    """Return True when ``REDIS_CLUSTER_MODE`` enables the cluster adapter."""
    source = os.environ if env is None else env
    return source.get("REDIS_CLUSTER_MODE", "").strip().lower() in _TRUTHY


def parse_cluster_url_kwargs(
    redis_url: str,
    *,
    parse_url_fn: Callable[[str], dict[str, Any]],
    ssl_connection_cls: type[Any],
) -> dict[str, Any]:
    """Parse ``REDIS_URL`` into ``RedisCluster`` keyword arguments.

    Mirrors ``RedisCluster.from_url`` while returning a plain dict so caller
    overrides (such as blocking ``socket_timeout`` and retry settings) can be
    applied *after* URL query parameters.
    """
    kwargs = dict(parse_url_fn(redis_url))
    raw_db = kwargs.get("db")
    if raw_db is not None and str(raw_db) not in ("", "0"):
        raise ValueError(
            f"Redis Cluster mode only supports database 0 (got db={raw_db!r})"
        )
    if kwargs.pop("connection_class", None) is ssl_connection_cls:
        kwargs["ssl"] = True
    # RedisCluster.__init__ does not accept retry_on_timeout (it uses retry_on_error).
    kwargs.pop("retry_on_timeout", None)
    return kwargs


def build_cluster_clients(
    redis_url: str,
    *,
    max_connections: int,
    blocking_max_connections: int,
    health_check_interval: float,
    retry_attempts: int,
    blocking_socket_timeout: float,
    cluster_cls: type[Any] | None = None,
    parse_url_fn: Callable[[str], dict[str, Any]] | None = None,
    ssl_connection_cls: type[Any] | None = None,
    retry_cls: type[Any] | None = None,
    backoff_cls: type[Any] | None = None,
    retry_errors: list[type[BaseException]] | None = None,
) -> tuple[Any, Any]:
    """Construct the regular and blocking ``RedisCluster`` clients."""
    if cluster_cls is None:
        cluster_cls = importlib.import_module("redis.asyncio.cluster").RedisCluster
    if parse_url_fn is None or ssl_connection_cls is None:
        conn_mod = importlib.import_module("redis.asyncio.connection")
        parse_url_fn = parse_url_fn or conn_mod.parse_url
        ssl_connection_cls = ssl_connection_cls or conn_mod.SSLConnection
    if retry_cls is None:
        retry_cls = importlib.import_module("redis.asyncio.retry").Retry
    if backoff_cls is None:
        backoff_cls = importlib.import_module("redis.backoff").ExponentialBackoff
    if retry_errors is None:
        exc_mod = importlib.import_module("redis.exceptions")
        retry_errors = [exc_mod.ConnectionError, exc_mod.TimeoutError]

    assert parse_url_fn is not None and ssl_connection_cls is not None
    base_kwargs = parse_cluster_url_kwargs(
        redis_url,
        parse_url_fn=parse_url_fn,
        ssl_connection_cls=ssl_connection_cls,
    )

    client_kwargs = {
        "max_connections": max_connections,
        "decode_responses": True,
        "health_check_interval": health_check_interval,
        "retry": retry_cls(backoff_cls(cap=1.0, base=0.05), retry_attempts),
        "retry_on_error": list(retry_errors),
        **base_kwargs,
    }
    client = cluster_cls(**client_kwargs)

    # BLPOP needs a read timeout longer than its block and zero socket-level
    # retries (matching upstream RedisManager.initialize). URL query parameters
    # must not override these safety settings.
    blocking_kwargs = {
        **base_kwargs,
        "max_connections": blocking_max_connections,
        "decode_responses": True,
        "health_check_interval": health_check_interval,
        "socket_timeout": blocking_socket_timeout,
        "retry": None,
        "retry_on_error": [],
    }
    blocking_kwargs.pop("retry_on_timeout", None)
    blocking_client = cluster_cls(**blocking_kwargs)
    return client, blocking_client


def _make_cluster_initialize(
    settings_provider: Callable[[], Any],
    client_builder: Callable[..., tuple[Any, Any]] = build_cluster_clients,
) -> Callable[[Any], Any]:
    async def _initialize_cluster(manager: Any) -> None:
        if manager._client is not None:
            return

        settings = settings_provider()
        redis_url = settings.redis.REDIS_URL
        client, blocking_client = client_builder(
            redis_url,
            max_connections=settings.redis.REDIS_MAX_CONNECTIONS,
            blocking_max_connections=settings.worker.WORKER_COUNT + 2,
            health_check_interval=settings.redis.REDIS_HEALTH_CHECK_INTERVAL,
            retry_attempts=settings.redis.REDIS_RETRY_ATTEMPTS,
            blocking_socket_timeout=settings.worker.BLOCKING_SOCKET_TIMEOUT_SECONDS,
        )
        try:
            await client.initialize()
            await blocking_client.initialize()
            await client.ping()
        except Exception:
            for conn in (blocking_client, client):
                try:
                    await conn.aclose()
                except Exception:
                    logger.debug(
                        "Failed closing partially initialized RedisCluster client",
                        exc_info=True,
                    )
            raise

        manager._pool = None
        manager._blocking_pool = None
        manager._client = client
        manager._blocking_client = blocking_client
        parsed = urlparse(redis_url)
        logger.info(
            "Redis Cluster broker initialized (host=%s, port=%s)",
            parsed.hostname,
            parsed.port,
        )

    return _initialize_cluster


def install_redis_cluster_adapter(
    *,
    env: Mapping[str, str] | None = None,
    manager_cls: type[Any] | None = None,
    settings_provider: Callable[[], Any] | None = None,
    client_builder: Callable[..., tuple[Any, Any]] = build_cluster_clients,
) -> bool:
    """Enable Redis Cluster support on Aegra's ``RedisManager`` when opted in.

    Returns ``True`` when the adapter is active (including repeat idempotent
    calls), or ``False`` when ``REDIS_CLUSTER_MODE`` is disabled.
    """
    if not is_cluster_mode(env):
        return False

    if manager_cls is None:
        manager_cls = importlib.import_module(
            "aegra_api.core.redis_manager"
        ).RedisManager
    if settings_provider is None:

        def _load_settings() -> Any:
            return importlib.import_module("aegra_api.settings").settings

        settings_provider = _load_settings

    if hasattr(manager_cls, _ORIG_ATTR):
        return True

    setattr(manager_cls, _ORIG_ATTR, manager_cls.initialize)
    manager_cls.initialize = _make_cluster_initialize(settings_provider, client_builder)
    logger.info(
        "Installed thin Redis Cluster adapter on aegra_api.core.redis_manager.RedisManager"
    )
    return True


def uninstall_redis_cluster_adapter(manager_cls: type[Any] | None = None) -> bool:
    """Restore upstream ``RedisManager.initialize`` if patched."""
    if manager_cls is None:
        manager_cls = importlib.import_module(
            "aegra_api.core.redis_manager"
        ).RedisManager
    original = getattr(manager_cls, _ORIG_ATTR, None)
    if original is None:
        return False
    manager_cls.initialize = original
    delattr(manager_cls, _ORIG_ATTR)
    return True
