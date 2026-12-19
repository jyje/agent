"""The local desktop user's device logins must never be exposed via the LAN proxy."""

import os
import re
import shutil
import tempfile
from pathlib import Path
from tempfile import NamedTemporaryFile

from urllib.parse import urlparse

from fastapi import HTTPException, Request

LOCAL_ORIGINS = {
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (3000, 1420)
}
_PRIVATE_IPV4 = re.compile(r"^(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+$")
_SAFE_USER = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def _trusted_origin(origin: str | None) -> bool:
    if not origin:
        return False
    if origin in LOCAL_ORIGINS:
        return True
    parsed = urlparse(origin)
    return (
        parsed.scheme == "http"
        and parsed.port in {3000, 1420}
        and bool(parsed.hostname and _PRIVATE_IPV4.fullmatch(parsed.hostname))
    )


def agent_header(request: Request, name: str, default: str = "") -> str:
    """Read X-Agent-<name> header, falling back to legacy X-Orbit-<name> during migration."""
    key = name.lower()
    value = request.headers.get(f"x-agent-{key}")
    if value is None:
        value = request.headers.get(f"x-orbit-{key}")
    return default if value is None else value


def migrate_legacy_data_dir(target: Path, legacy: Path | None = None) -> None:
    """Move legacy ~/.jyje/agent-orbit files into ~/.jyje/agent without clobbering existing data."""
    source = legacy if legacy is not None else (Path.home() / ".jyje" / "agent-orbit")
    if source == target or not source.is_dir() or source.is_symlink():
        return
    try:
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        for item in list(source.iterdir()):
            dest = target / item.name
            if not dest.exists():
                shutil.move(str(item), str(dest))
        try:
            source.rmdir()
        except OSError:
            pass
    except OSError:
        pass


def agent_data_dir() -> Path:
    root = Path.home() / ".jyje" / "agent"
    try:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        migrate_legacy_data_dir(root)
        return root
    except OSError:
        uid = os.getuid() if hasattr(os, "getuid") else "local"
        fallback = Path(tempfile.gettempdir()) / f"jyje-agent-{uid}"
        fallback.mkdir(mode=0o700, parents=True, exist_ok=True)
        return fallback


def device_directory(request: Request, provider: str, user: str | None = None) -> Path | None:
    if agent_header(request, "local") != "1":
        return None
    # The desktop sidecar has its own per-launch bearer check in main.py.
    if not os.getenv("AGENT_SIDECAR_TOKEN") and not (
        request.client
        and request.client.host == "127.0.0.1"
        and request.scope.get("server", (None,))[0] == "127.0.0.1"
        and request.headers.get("host") == "127.0.0.1:8000"
        and _trusted_origin(request.headers.get("origin"))
    ):
        raise HTTPException(403, "Saved device credentials are local only.")
    migrate_legacy_data_dir(Path.home() / ".jyje" / "agent")
    parts: tuple[str, ...]
    if user and user != "desktop":
        if not _SAFE_USER.fullmatch(user):
            raise HTTPException(403, "Invalid user scope for saved credentials.")
        parts = (".jyje", "agent", "auth", "users", user, provider)
    else:
        parts = (".jyje", "agent", "auth", provider)
    directory = Path.home()
    for part in parts:
        directory /= part
        directory.mkdir(mode=0o700, exist_ok=True)
        if directory.is_symlink() or (
            os.name != "nt"
            and (
                directory.stat().st_uid != os.getuid()
                or directory.stat().st_mode & (0o022 if part == ".jyje" else 0o077)
            )
        ):
            raise HTTPException(409, "Check private device directory permissions.")
    return directory


def write_private(path: Path, data: bytes):
    with NamedTemporaryFile(dir=path.parent, delete=False) as file:
        file.write(data)
    if os.name != "nt":
        os.chmod(file.name, 0o600)
    os.replace(file.name, path)
