"""Smoke test the packaged sidecar and the installed desktop app on this machine.

sidecar [binary]  run the PyInstaller binary through approval, restart and shutdown
install [bundle]  install the DMG or NSIS bundle to a temporary folder, launch it, remove it

Both use a temporary home folder, the FakeLLM and loopback ports only.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from threading import Timer

import httpx
import psutil

TAURI = Path(__file__).resolve().parent.parent / "apps" / "ui" / "tauri" / "src-tauri"
SIDECAR = "local-api"
TOKEN = "desktop-smoke-test"
WINDOWS = os.name == "nt"


def only(root: Path, pattern: str) -> Path:
    found = sorted(root.glob(pattern))
    if len(found) != 1:
        raise SystemExit(f"Expected one {pattern} in {root}, found {[p.name for p in found]}")
    return found[0]


def environment(home: Path) -> dict[str, str]:
    """Keep the user's data, provider keys and Python paths out of the test."""
    private = ("AGENT_", "LLM_", "LANGFUSE_", "OTEL_", "PYTHON")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(private)}
    return env | {
        "HOME": str(home),
        "USERPROFILE": str(home),
        "AGENT_STATE_PATH": str(home / "state.sqlite3"),
        "LLM_PROVIDER": "fake",
    }


def wait_for(predicate, message: str, seconds: float = 60):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if value := predicate():
            return value
        time.sleep(0.25)
    raise TimeoutError(message)


def stop(processes: list[psutil.Process]) -> None:
    for process in processes:
        try:
            process.kill()
        except psutil.NoSuchProcess:
            pass
    psutil.wait_procs(processes, timeout=10)


@contextmanager
def sidecar(binary: Path, home: Path) -> Generator[httpx.Client]:
    process = subprocess.Popen(
        [str(binary)],
        env=environment(home) | {"AGENT_SIDECAR_TOKEN": TOKEN},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdin and process.stdout
    # Killing a silent process closes its output and unblocks readline.
    watchdog = Timer(60, process.kill)
    watchdog.start()
    try:
        line = process.stdout.readline().strip()
        watchdog.cancel()
        assert line.startswith("AGENT_PORT="), f"Unexpected first line: {line!r}"
        url = f"http://127.0.0.1:{int(line.removeprefix('AGENT_PORT='))}"
        # Never route loopback requests through a configured proxy.
        with httpx.Client(
            base_url=url,
            headers={"Authorization": f"Bearer {TOKEN}"},
            timeout=30,
            trust_env=False,
        ) as api:
            yield api
        # The desktop app closes this pipe when it exits, even after a crash.
        process.stdin.close()
        assert process.wait(timeout=20) == 0, f"Sidecar exit code {process.returncode}"
    finally:
        watchdog.cancel()
        if process.poll() is None:
            parent = psutil.Process(process.pid)
            stop([*parent.children(recursive=True), parent])


def follow(api: httpx.Client, run_id: str, until: set[str]) -> dict:
    with api.stream("GET", f"/runs/{run_id}/events") as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("data: "):
                snapshot = json.loads(line[6:])
                if snapshot["status"] in until:
                    return snapshot
    raise AssertionError(f"The event stream ended before {until}")


def create(api: httpx.Client, kind: str, prompt: str) -> str:
    response = api.post("/runs", json={"kind": kind, "prompt": prompt})
    return response.raise_for_status().json()["id"]


def check_sidecar(binary: Path) -> None:
    ended = {"completed", "failed", "rejected", "cancelled"}
    with tempfile.TemporaryDirectory(prefix="agent-sidecar-", ignore_cleanup_errors=True) as tmp:
        home = Path(tmp)
        start = time.monotonic()
        with sidecar(binary, home) as api:
            api.get("/health").raise_for_status()
            print(f"PASS startup ({time.monotonic() - start:.1f}s)", flush=True)
            denied = httpx.get(f"{api.base_url}/health", trust_env=False)
            assert denied.status_code == 401, denied.status_code
            print("PASS requests without the launch token are rejected", flush=True)

            chat = follow(api, create(api, "chat", "Count words in one two three"), ended)
            assert chat["status"] == "completed" and "3" in chat["output"], chat
            print("PASS Deep Agents chat with a tool call", flush=True)

            run_id = create(api, "pipeline", "one   two")
            assert follow(api, run_id, ended | {"waiting"})["status"] == "waiting"
        print("PASS the sidecar exits when its parent closes the pipe", flush=True)

        with sidecar(binary, home) as api:
            api.post(f"/runs/{run_id}/resume", json={"approved": True}).raise_for_status()
            done = follow(api, run_id, ended)
            assert (done["status"], done["output"]) == ("completed", "one two"), done
        print("PASS approval resumes after a restart", flush=True)


@contextmanager
def installed(bundle: Path, target: Path) -> Generator[Path]:
    """Install one release bundle and yield the executable it contains."""
    if bundle.suffix == ".dmg":
        mount = target / "mount"
        subprocess.run(
            ["hdiutil", "attach", str(bundle), "-nobrowse", "-readonly", "-mountpoint", str(mount)],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        try:
            source = only(mount, "*.app")
            app = target / source.name
            shutil.copytree(source, app, symlinks=True)
        finally:
            subprocess.run(["hdiutil", "detach", str(mount), "-quiet"], check=True)
        programs = [p for p in (app / "Contents" / "MacOS").iterdir() if p.name != SIDECAR]
        assert len(programs) == 1, programs
        yield programs[0]
        return
    folder = target / "app"
    # NSIS takes an unquoted /D as the last argument.
    subprocess.run([str(bundle), "/S", f"/D={folder}"], check=True, timeout=300)
    uninstall = folder / "uninstall.exe"
    names = {uninstall.name, f"{SIDECAR}.exe"}
    programs = [p for p in folder.glob("*.exe") if p.name not in names]
    assert len(programs) == 1 and uninstall.exists(), list(folder.iterdir())
    yield programs[0]
    # _? keeps the uninstaller in place so that this call waits for it.
    subprocess.run([str(uninstall), "/S", f"_?={folder}"], check=True, timeout=300)
    assert not programs[0].exists(), "The uninstaller left the app behind"
    print("PASS uninstall", flush=True)


def listening(app: psutil.Process) -> tuple[list[psutil.Process], int] | None:
    """Return the app's process tree and the sidecar port once it accepts connections."""
    if not app.is_running() or app.status() == psutil.STATUS_ZOMBIE:
        raise SystemExit("The app exited before its local API started")
    tree = app.children(recursive=True)
    for process in tree:
        try:
            if not process.name().startswith(SIDECAR):
                continue
            for item in process.net_connections(kind="tcp"):
                if item.status == psutil.CONN_LISTEN:
                    assert item.laddr.ip == "127.0.0.1", item.laddr
                    return tree, item.laddr.port
        except psutil.NoSuchProcess:
            continue
    return None


def check_app(program: Path, home: Path) -> None:
    start = time.monotonic()
    app = psutil.Popen([str(program)], env=environment(home))
    tree: list[psutil.Process] = []
    try:
        # Vue asks Rust for the sidecar, so a listening port proves that the
        # window loaded the bundled frontend and its IPC call succeeded.
        tree, port = wait_for(lambda: listening(app), "The local API did not start", 90)
        response = httpx.get(f"http://127.0.0.1:{port}/health", trust_env=False, timeout=10)
        assert response.status_code == 401, response.status_code
        assert (home / "state.sqlite3").exists()
        print(f"PASS installed app started its local API ({time.monotonic() - start:.1f}s)", flush=True)
        time.sleep(3)
        assert app.is_running() and any(p.is_running() for p in tree), "The app did not stay open"
        # A forced exit skips Tauri's cleanup. The sidecar must still notice.
        app.kill()
        app.wait(timeout=20)
        sidecars = [p for p in tree if p.is_running()]
        _, alive = psutil.wait_procs(sidecars, timeout=20)
        assert not alive, f"Left running: {alive}"
        print("PASS the local API stops after a forced app exit", flush=True)
    finally:
        stop([p for p in [*tree, app] if p.is_running()])


def check_install(bundle: Path) -> None:
    with tempfile.TemporaryDirectory(prefix="agent-desktop-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp).resolve()
        home = root / "home"
        home.mkdir()
        with installed(bundle, root) as program:
            print(f"PASS install {bundle.name}", flush=True)
            check_app(program, home)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("case", choices=["sidecar", "install"])
    parser.add_argument("path", type=Path, nargs="?", help="Defaults to this checkout's build")
    args = parser.parse_args()
    if args.case == "sidecar":
        check_sidecar(args.path or only(TAURI / "binaries", f"{SIDECAR}-*"))
    elif sys.platform not in {"darwin", "win32"}:
        raise SystemExit("Installer checks support macOS and Windows")
    else:
        pattern = "nsis/*-setup.exe" if WINDOWS else "dmg/*.dmg"
        check_install(args.path or only(TAURI / "target" / "release" / "bundle", pattern))


if __name__ == "__main__":
    main()
