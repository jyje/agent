"""Start the FastAPI development server with source reload."""

import os

import uvicorn


if __name__ == "__main__":
    os.environ.setdefault("LLM_PROVIDER", "fake")
    uvicorn.run(
        "apps.api.fastapi.main:app",
        host="127.0.0.1",
        port=8000,
        reload=True,
        reload_dirs=["apps/api/fastapi", "core/src"],
    )
