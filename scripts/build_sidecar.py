"""Build the local API for the current Rust host and stage it for Tauri."""
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
version = subprocess.check_output(["rustc", "-vV"], text=True)
target = next(line.removeprefix("host: ") for line in version.splitlines() if line.startswith("host: "))
tauri = root / "apps" / "ui" / "tauri" / "src-tauri"

subprocess.run(
    [
        sys.executable, "-m", "PyInstaller", "--noconfirm", "--onefile",
        "--name", f"local-api-{target}",
        "--distpath", str(tauri / "binaries"),
        "--workpath", str(root / "dist" / "sidecar" / "build"),
        "--specpath", str(root / "dist" / "sidecar"),
        "--paths", str(root),
        "--collect-all", "deepagents",
        "--collect-submodules", "a2ui",
        "--collect-submodules", "uvicorn",
        "--copy-metadata", "langchain-openai",
        "--collect-submodules", "langchain_openai",
        "--copy-metadata", "langchain-openrouter",
        "--copy-metadata", "langchain-anthropic",
        "--copy-metadata", "langchain-nvidia-ai-endpoints",
        str(root / "apps" / "api" / "fastapi" / "sidecar.py"),
    ],
    cwd=root,
    env={**os.environ, "PYINSTALLER_CONFIG_DIR": str(root / "dist" / "sidecar" / "cache")},
    check=True,
)
