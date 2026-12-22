"""Allowlisted local agent launcher under ~/.jyje/agent/bin/ (disabled in cloud profile)."""

from __future__ import annotations

import asyncio
import os
import stat
from pathlib import Path
from typing import Awaitable, Callable

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from apps.api.fastapi.runtime_manager import local_bin_dir, runtime_capabilities

ALLOWED_LAUNCHERS: tuple[str, ...] = (
    "local-agent",
    "local-agent.sh",
    "aegra-local",
    "aegra-local.sh",
)


class LocalStartRequest(BaseModel):
    launcher: str | None = None


def _is_executable_file(path: Path, bin_root: Path) -> bool:
    if not path.exists() or path.is_dir() or path.is_symlink():
        return False
    try:
        resolved_root = bin_root.resolve()
        resolved_path = path.resolve()
    except OSError:
        return False
    if resolved_path.parent != resolved_root:
        return False
    if os.name == "nt":
        return True
    try:
        mode = resolved_path.stat().st_mode
    except OSError:
        return False
    return stat.S_ISREG(mode) and bool(mode & stat.S_IXUSR)


class LocalLauncher:
    """Manages an optional local agent process started from ~/.jyje/agent/bin/."""

    def __init__(self) -> None:
        self._proc: asyncio.subprocess.Process | None = None
        self._launcher_name: str | None = None
        self._lock = asyncio.Lock()

    def _ensure_allowed(self) -> Path:
        caps = runtime_capabilities()
        if not caps["allow_local_runtime"]:
            raise HTTPException(403, "Local launcher routes are disabled in cloud deployment profile.")
        root = local_bin_dir()
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        return root

    def available_launchers(self) -> list[str]:
        caps = runtime_capabilities()
        if not caps["allow_local_runtime"]:
            return []
        root = local_bin_dir()
        if not root.is_dir():
            return []
        return [name for name in ALLOWED_LAUNCHERS if _is_executable_file(root / name, root)]

    def status(self) -> dict[str, object]:
        caps = runtime_capabilities()
        if not caps["allow_local_runtime"]:
            raise HTTPException(403, "Local launcher routes are disabled in cloud deployment profile.")
        running = self._proc is not None and self._proc.returncode is None
        return {
            "bin_dir": str(local_bin_dir()),
            "available": self.available_launchers(),
            "allowed_names": list(ALLOWED_LAUNCHERS),
            "running": running,
            "pid": self._proc.pid if running and self._proc else None,
            "launcher": self._launcher_name if running else None,
            "exit_code": None if running else (self._proc.returncode if self._proc else None),
        }

    async def start(self, name: str | None = None) -> dict[str, object]:
        async with self._lock:
            root = self._ensure_allowed()
            if self._proc is not None and self._proc.returncode is None:
                return self.status()

            available = self.available_launchers()
            if name is not None:
                cleaned = name.strip()
                if cleaned not in ALLOWED_LAUNCHERS or "/" in cleaned or "\\" in cleaned:
                    raise HTTPException(422, f"Launcher must be one of: {', '.join(ALLOWED_LAUNCHERS)}")
                if cleaned not in available:
                    raise HTTPException(
                        404,
                        f"Executable '{cleaned}' was not found or is not executable in {root}.",
                    )
                chosen = cleaned
            else:
                if not available:
                    raise HTTPException(
                        404,
                        f"No allowlisted executable found in {root}. "
                        f"Place one of ({', '.join(ALLOWED_LAUNCHERS)}) with +x permission.",
                    )
                chosen = available[0]

            target = root / chosen
            if not _is_executable_file(target, root):
                raise HTTPException(403, "Launcher failed executable safety validation.")

            self._proc = await asyncio.create_subprocess_exec(
                str(target),
                cwd=str(root),
                stdout=asyncio.subprocess.DEVNULL,
                stderr=asyncio.subprocess.DEVNULL,
            )
            self._launcher_name = chosen
            return self.status()

    async def stop(self) -> dict[str, object]:
        async with self._lock:
            self._ensure_allowed()
            await self.shutdown()
            return self.status()

    async def shutdown(self) -> None:
        proc = self._proc
        if proc is None or proc.returncode is not None:
            return
        try:
            proc.terminate()
            await asyncio.wait_for(proc.wait(), timeout=3.0)
        except asyncio.TimeoutError:
            proc.kill()
            await proc.wait()
        except ProcessLookupError:
            pass


def build_local_runtime_router(
    launcher: LocalLauncher,
    *,
    require_access: Callable[[Request], Awaitable[object]],
) -> APIRouter:
    router = APIRouter(prefix="/runtime/local", tags=["runtime-local"])

    @router.get("/status")
    async def local_status(request: Request) -> dict[str, object]:
        await require_access(request)
        return launcher.status()

    @router.post("/start")
    async def local_start(request: Request, body: LocalStartRequest | None = None) -> dict[str, object]:
        await require_access(request)
        return await launcher.start(body.launcher if body else None)

    @router.post("/stop")
    async def local_stop(request: Request) -> dict[str, object]:
        await require_access(request)
        return await launcher.stop()

    return router
