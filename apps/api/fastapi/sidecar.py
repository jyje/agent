"""Package this entry point for the Tauri desktop app."""
import os
import socket
import sys
from threading import Thread


def main():
    if not os.getenv("AGENT_SIDECAR_TOKEN"):
        raise SystemExit("Missing sidecar token")

    os.environ.setdefault("LLM_PROVIDER", "fake")
    import uvicorn

    from apps.api.fastapi.main import app

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        print(f"AGENT_PORT={listener.getsockname()[1]}", flush=True)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))

        def stop_when_parent_exits():
            sys.stdin.buffer.read()
            server.should_exit = True

        if sys.stdin is not None:
            Thread(target=stop_when_parent_exits, daemon=True).start()
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
