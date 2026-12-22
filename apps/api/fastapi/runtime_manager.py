"""Live runtime switching, persistence, and cloud/local deployment policy."""

from __future__ import annotations

import ipaddress
import json
import os
import socket
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from urllib.parse import urlparse

from fastapi import HTTPException

from apps.api.fastapi.aegra_runtime import AegraRuntime
from apps.api.fastapi.device_store import agent_data_dir, write_private
from apps.api.fastapi.execution_runtime import (
    ExecutionMode,
    LocalRuntime,
    normalize_execution_mode,
)

DeploymentProfile = Literal["local", "cloud"]


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off"}


def deployment_profile() -> DeploymentProfile:
    raw = os.getenv("AGENT_DEPLOYMENT_PROFILE", "local").strip().lower()
    return "cloud" if raw == "cloud" else "local"


def runtime_capabilities() -> dict[str, object]:
    profile = deployment_profile()
    allow_local = _env_flag("AGENT_ALLOW_LOCAL_RUNTIME", profile != "cloud")
    allow_remote_switch = _env_flag("AGENT_ALLOW_REMOTE_SWITCH", profile != "cloud")
    return {
        "profile": profile,
        "allow_local_runtime": allow_local,
        "allow_remote_switch": allow_remote_switch,
        "can_switch_mode": allow_local or allow_remote_switch,
        "local_bin_dir": str(local_bin_dir()) if allow_local else None,
    }


def runtime_config_path() -> Path:
    configured = os.getenv("AGENT_STATE_PATH", "").strip()
    if configured:
        root = Path(configured).expanduser().parent
        root.mkdir(parents=True, exist_ok=True)
        return root / "runtime.json"
    return agent_data_dir() / "runtime.json"


def local_bin_dir() -> Path:
    configured = os.getenv("AGENT_LOCAL_BIN_DIR", "").strip()
    if configured:
        return Path(configured).expanduser()
    return runtime_config_path().parent / "bin"


def _is_blocked_cloud_host(hostname: str) -> bool:
    lowered = hostname.strip().lower().rstrip(".")
    if lowered in {"localhost", "metadata.google.internal"}:
        return True
    try:
        ip = ipaddress.ip_address(lowered)
        return (
            ip.is_loopback
            or ip.is_link_local
            or ip.is_private
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        )
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(lowered, None)
    except OSError:
        return False
    for info in infos:
        addr = info[4][0]
        try:
            ip = ipaddress.ip_address(addr)
        except ValueError:
            continue
        if (
            ip.is_loopback
            or ip.is_link_local
            or ip.is_private
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return True
    return False


def validate_remote_url(raw_url: str, *, profile: DeploymentProfile | None = None) -> str:
    url = raw_url.strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise HTTPException(422, "Remote agent server URL must use http:// or https:// with a valid host.")
    active_profile = profile or deployment_profile()
    if (
        active_profile == "cloud"
        and not _env_flag("AGENT_ALLOW_PRIVATE_REMOTE_URLS", False)
        and _is_blocked_cloud_host(parsed.hostname)
    ):
        raise HTTPException(
            403,
            "Private, loopback, and metadata addresses are blocked in cloud deployment profile.",
        )
    return url


@dataclass
class RuntimeConfig:
    mode: ExecutionMode = "local"
    remote_url: str = ""
    remote_api_key: str = ""
    remote_version: str | None = None

    def to_disk(self) -> dict[str, object]:
        return {
            "mode": self.mode,
            "remote_url": self.remote_url,
            "remote_api_key": self.remote_api_key,
            "remote_version": self.remote_version,
        }


def _load_saved_config() -> RuntimeConfig | None:
    path = runtime_config_path()
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    try:
        mode = normalize_execution_mode(str(data.get("mode") or "local"))
    except ValueError:
        mode = "local"
    return RuntimeConfig(
        mode=mode,
        remote_url=str(data.get("remote_url") or "").strip().rstrip("/"),
        remote_api_key=str(data.get("remote_api_key") or ""),
        remote_version=(
            str(data["remote_version"])
            if isinstance(data.get("remote_version"), str) and data["remote_version"]
            else None
        ),
    )


class RuntimeManager:
    """Holds the active execution runtime and supports live hot-swapping between local and remote."""

    def __init__(self, *, local_runtime: LocalRuntime):
        self.local_runtime = local_runtime
        self._aegra: AegraRuntime | None = None
        self.config = self._initial_config()
        self._apply_runtime()

    def _initial_config(self) -> RuntimeConfig:
        caps = runtime_capabilities()
        saved = _load_saved_config()
        env_mode_raw = os.getenv("AGENT_EXECUTION_MODE", "").strip()
        env_url = os.getenv("AEGRA_URL", "").strip().rstrip("/")
        env_key = os.getenv("AEGRA_API_KEY", "")

        remote_url = env_url or (saved.remote_url if saved else "") or "http://127.0.0.1:2026"
        remote_api_key = env_key or (saved.remote_api_key if saved else "")
        remote_version = saved.remote_version if saved else None

        if not caps["allow_local_runtime"]:
            mode: ExecutionMode = "remote"
        elif env_mode_raw:
            mode = normalize_execution_mode(env_mode_raw)
        elif saved is not None:
            mode = saved.mode
        else:
            mode = "local"

        if mode == "remote" and not (env_url or (saved and saved.remote_url)):
            if env_mode_raw:
                raise ValueError("AEGRA_URL is required in remote/aegra mode.")
            mode = "local" if caps["allow_local_runtime"] else "remote"

        return RuntimeConfig(
            mode=mode,
            remote_url=remote_url,
            remote_api_key=remote_api_key,
            remote_version=remote_version,
        )

    def _apply_runtime(self) -> None:
        if self.config.mode == "remote":
            if not self.config.remote_url:
                raise ValueError("AEGRA_URL is required in remote/aegra mode.")
            self._aegra = AegraRuntime(
                self.config.remote_url,
                api_key=self.config.remote_api_key or None,
            )
        else:
            self._aegra = None

    def _save(self) -> None:
        caps = runtime_capabilities()
        if not caps["can_switch_mode"]:
            return
        path = runtime_config_path()
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        write_private(path, json.dumps(self.config.to_disk(), indent=2).encode("utf-8"))

    @property
    def mode(self) -> ExecutionMode:
        return self.config.mode

    def aegra_runtime(self) -> AegraRuntime | None:
        return self._aegra

    def current(self) -> AegraRuntime | LocalRuntime:
        return self._aegra if self._aegra is not None else self.local_runtime

    async def status(self, *, probe: bool = True) -> dict[str, object]:
        caps = runtime_capabilities()
        connected = False
        server = "aegra"
        version = self.config.remote_version
        graphs: list[str] = []
        latency_ms: float | None = None
        error: str | None = None

        if self._aegra is not None:
            if probe:
                info = await self._aegra.server_info()
                connected = bool(info.get("connected"))
                server = str(info.get("server") or "aegra")
                detected = info.get("version")
                if isinstance(detected, str) and detected:
                    version = detected
                    self.config.remote_version = detected
                raw_graphs = info.get("graphs")
                if isinstance(raw_graphs, list):
                    graphs = [str(g) for g in raw_graphs]
                raw_latency = info.get("latency_ms")
                if isinstance(raw_latency, (int, float)):
                    latency_ms = float(raw_latency)
                raw_error = info.get("error")
                if isinstance(raw_error, str):
                    error = raw_error
        return {
            "mode": self.config.mode,
            "remote_url": self.config.remote_url,
            "has_remote_api_key": bool(self.config.remote_api_key),
            "remote_connected": connected if self.config.mode == "remote" else None,
            "remote_server": server,
            "remote_version": version,
            "remote_graphs": graphs,
            "remote_latency_ms": latency_ms,
            "remote_error": error,
            "capabilities": caps,
        }

    async def test_remote(
        self,
        url: str,
        *,
        api_key: str | None = None,
    ) -> dict[str, object]:
        validated_url = validate_remote_url(url)
        effective_key = api_key if api_key is not None else self.config.remote_api_key
        probe_runtime = AegraRuntime(validated_url, api_key=effective_key or None)
        info = await probe_runtime.server_info()
        provider_count = 0
        if info.get("connected"):
            catalog = await probe_runtime.remote_catalog(depth=0)
            providers = catalog.get("providers")
            if isinstance(providers, list):
                provider_count = len(providers)
        return {
            **info,
            "provider_count": provider_count,
        }

    async def update(
        self,
        mode: str,
        *,
        remote_url: str | None = None,
        remote_api_key: str | None = None,
        clear_api_key: bool = False,
    ) -> dict[str, object]:
        caps = runtime_capabilities()
        try:
            target_mode = normalize_execution_mode(mode)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

        if target_mode == "local" and not caps["allow_local_runtime"]:
            raise HTTPException(403, "Local runtime mode is disabled in this deployment.")

        if target_mode == "remote":
            candidate_url = remote_url if remote_url is not None else self.config.remote_url
            if not candidate_url or not candidate_url.strip():
                raise HTTPException(422, "Remote agent server URL is required.")
            validated_url = validate_remote_url(candidate_url)
            if (
                not caps["allow_remote_switch"]
                and validated_url != self.config.remote_url
            ):
                raise HTTPException(403, "Changing the remote server URL is disabled in this deployment.")
            self.config.remote_url = validated_url
            if clear_api_key:
                self.config.remote_api_key = ""
            elif remote_api_key is not None and remote_api_key.strip():
                self.config.remote_api_key = remote_api_key.strip()
        elif remote_url is not None and remote_url.strip() and caps["allow_remote_switch"]:
            self.config.remote_url = validate_remote_url(remote_url)

        self.config.mode = target_mode
        self._apply_runtime()
        result = await self.status(probe=target_mode == "remote")
        self._save()
        return result
