"""Locate published endpoints using the same Compose project as fault injection."""

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def aegra_compose(project: str) -> list[str]:
    return ["docker", "compose", "-p", project, "-f", str(ROOT / "compose.aegra.yml")]


def published_url(compose: list[str], service: str, port: int) -> str:
    address = subprocess.check_output(
        [*compose, "port", service, str(port)], cwd=ROOT, text=True, timeout=15
    ).strip()
    if not address.startswith("127.0.0.1:") or not address.rpartition(":")[2].isdigit():
        raise RuntimeError(
            f"{service} must publish one loopback endpoint, got {address!r}"
        )
    return f"http://{address}"
