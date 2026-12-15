"""The local desktop user's device logins must never be exposed via the LAN proxy."""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import HTTPException, Request

LOCAL_ORIGINS = {
    f"http://{host}:{port}" for host in ("localhost", "127.0.0.1") for port in (3000, 1420)
}
_SAFE_USER = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def device_directory(request: Request, provider: str, user: str | None = None) -> Path | None:
    if request.headers.get("x-orbit-local") != "1":
        return None
    # The desktop sidecar has its own per-launch bearer check in main.py.
    if not os.getenv("AGENT_SIDECAR_TOKEN") and not (
        request.client
        and request.client.host == "127.0.0.1"
        and request.scope.get("server", (None,))[0] == "127.0.0.1"
        and request.headers.get("host") == "127.0.0.1:8000"
        and request.headers.get("origin") in LOCAL_ORIGINS
    ):
        raise HTTPException(403, "Saved device credentials are local only.")
    parts: tuple[str, ...]
    if user and user != "desktop":
        if not _SAFE_USER.fullmatch(user):
            raise HTTPException(403, "Invalid user scope for saved credentials.")
        parts = (".jyje", "agent-orbit", "auth", "users", user, provider)
    else:
        parts = (".jyje", "agent-orbit", "auth", provider)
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
