"""Guest view: try the app without an account, and without anything being stored.

Two processes share this file. The normal API runs `GuestGateway`, which passes every request of a guest on
before it can reach the store. The guest server (AGENT_GUEST_SERVER=1) answers them from memory. It refuses to
start when it is given a way to store data, so a mistake in a route cannot write a guest's data.
"""

from __future__ import annotations

import os
import re
import time
from collections.abc import AsyncIterator, Iterable, Mapping
from typing import Protocol
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from .auth import (
    SESSION_COOKIE,
    SignInMethod,
    is_secure_request,
    read_session_cookie,
    sign_in_methods,
)

GUEST_COOKIE = "agent_guest"
GUEST_MAX_AGE = 12 * 3600
_GUEST_COOKIE = re.compile(r"[A-Za-z0-9_-]{32,128}")
MAX_BODY = 256 * 1024

# Memory limits of the guest server.
KEEP_SECONDS = 3600
KEEP_EVENTS_SECONDS = 60
MAX_RUNS = 200
MAX_RUNS_PER_GUEST = 60
MAX_ACTIVE = 16
MAX_ACTIVE_PER_GUEST = 4

_ID = r"[0-9a-fA-F-]{36}"
# Everything else, such as provider keys, device logins and runtime settings, needs an account.
_ROUTES = [
    (method, re.compile(path))
    for method, path in (
        ("GET", r"/providers/default"),
        ("POST", r"/runs"),
        ("GET", rf"/runs/{_ID}(/events|/observability)?"),
        ("POST", rf"/runs/{_ID}/(resume|cancel|feedback)"),
        ("GET", r"/observability"),
        ("GET", rf"/sessions(/{_ID})?"),
        ("DELETE", rf"/sessions/{_ID}"),
    )
]
_REQUEST_HEADERS = ("accept", "content-type", "last-event-id", "x-agent-provider", "x-agent-workspace")
_RESPONSE_HEADERS = ("content-type", "cache-control", "x-accel-buffering")
# Each of these would let the guest server store or send data.
_FORBIDDEN = (
    "AGENT_RUN_DATABASE_URL", "DATABASE_URL", "REDIS_URL", "AEGRA_URL", "OTEL_EXPORTER_OTLP_ENDPOINT",
    "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "LANGFUSE_BASE_URL", "LANGFUSE_SECRET_KEY", "AGENT_GUEST_URL",
    "AGENT_USER_TOKENS", "AGENT_API_TOKEN", "AGENT_OIDC_ENABLED", "AGENT_OIDC_CLIENT_SECRET",
)
_REQUIRED = {"AGENT_STATE_PATH": "none", "AGENT_EXECUTION_MODE": "local", "LLM_PROVIDER": "fake"}


def is_guest_server(env: Mapping[str, str] = os.environ) -> bool:
    return env.get("AGENT_GUEST_SERVER", "").strip() == "1"


def require_isolation(env: Mapping[str, str] = os.environ) -> None:
    """Stop the guest server before it opens anything, unless it can only use memory."""
    present = [name for name in _FORBIDDEN if env.get(name, "").strip()]
    if present:
        raise RuntimeError("The guest server must not have " + ", ".join(present) + ".")
    for name, value in _REQUIRED.items():
        if env.get(name, "").strip().lower() != value:
            raise RuntimeError(f"The guest server needs {name}={value}.")


def guest_url(env: Mapping[str, str] = os.environ) -> str:
    """Address of the guest server, or an empty string when the guest view is off."""
    url = env.get("AGENT_GUEST_URL", "").strip().rstrip("/")
    # The desktop app has one user and no sign-in page.
    if not url or env.get("AGENT_SIDECAR_TOKEN"):
        return ""
    parts = urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise ValueError("AGENT_GUEST_URL must be an http or https address.")
    return url


def browser_methods() -> list[SignInMethod]:
    """What the sign-in page offers. The guest view only exists where sign-in is required."""
    methods = sign_in_methods()
    return [*methods, SignInMethod("guest")] if methods and guest_url() else methods


def set_guest_cookie(response: Response, request: Request, value: str) -> None:
    response.set_cookie(
        GUEST_COOKIE, value, max_age=GUEST_MAX_AGE, path="/",
        httponly=True, samesite="lax", secure=is_secure_request(request),
    )


def clear_guest_cookie(response: Response, request: Request) -> None:
    response.delete_cookie(
        GUEST_COOKIE, path="/", httponly=True, samesite="lax", secure=is_secure_request(request)
    )


def guest_id(request: Request) -> str:
    """The guest's cookie. An account's session or token always wins over it."""
    if request.headers.get("authorization") or read_session_cookie(request):
        return ""
    value = request.cookies.get(GUEST_COOKIE, "")
    return value if _GUEST_COOKIE.fullmatch(value) else ""


class GuestGateway:
    """Pass a guest's requests to the guest server. The API's own routes and store never see them."""

    def __init__(self, app: ASGIApp, url: str, transport: httpx.AsyncBaseTransport | None = None):
        self.app = app
        self.url = url
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(10, read=60), transport=transport, follow_redirects=False, trust_env=False
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/health" or scope["path"].startswith("/auth/"):
            return await self.app(scope, receive, send)
        request = Request(scope, receive)
        guest = guest_id(request)
        if not guest:
            return await self.app(scope, receive, send)
        response = await self._forward(request, guest)
        await response(scope, receive, send)

    async def _forward(self, request: Request, guest: str) -> Response:
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > MAX_BODY:
                return JSONResponse({"detail": "This request is too large."}, status_code=413)
        headers = {name: request.headers[name] for name in _REQUEST_HEADERS if name in request.headers}
        headers |= {"cookie": f"{SESSION_COOKIE}={guest}", "accept-encoding": "identity"}
        url = httpx.URL(self.url + request.url.path, query=request.url.query.encode())
        try:
            upstream = await self.client.send(
                self.client.build_request(request.method, url, headers=headers, content=body), stream=True
            )
        except httpx.HTTPError:
            return JSONResponse({"detail": "The guest view is unavailable. Try again later."}, status_code=503)

        async def stream() -> AsyncIterator[bytes]:
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            except httpx.HTTPError:
                # The browser reconnects to an event stream that ends early.
                return
            finally:
                await upstream.aclose()

        kept = {name: upstream.headers[name] for name in _RESPONSE_HEADERS if name in upstream.headers}
        return StreamingResponse(stream(), status_code=upstream.status_code, headers=kept)


class GuestOnly:
    """The guest server's own door: a short list of routes, the offline model and no keys."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["path"] == "/health":
            return await self.app(scope, receive, send)
        if refusal := self._refusal(Request(scope)):
            return await JSONResponse({"detail": refusal[1]}, status_code=refusal[0])(scope, receive, send)
        headers = [(name, value) for name, value in scope["headers"] if name.decode("latin-1") in {
            *_REQUEST_HEADERS, "cookie", "content-length", "host",
        }]
        await self.app({**scope, "headers": headers}, receive, send)

    def _refusal(self, request: Request) -> tuple[int, str] | None:
        if not _GUEST_COOKIE.fullmatch(request.cookies.get(SESSION_COOKIE, "")):
            return 401, "Authentication required."
        path = request.scope["path"]
        if not any(request.method == method and route.fullmatch(path) for method, route in _ROUTES):
            return 403, "Sign in to use this."
        if request.headers.get("x-agent-provider", "") not in {"", "fake", "none"}:
            return 403, "The guest view uses the offline model only. Sign in to choose another one."
        size = request.headers.get("content-length", "0" if request.method != "POST" else "")
        if not size.isdigit() or int(size) > MAX_BODY:
            return 413, "This request is too large."
        return None


class GuestRun(Protocol):
    owner: str
    touched: float

    @property
    def thread(self) -> UUID: ...

    @property
    def active(self) -> bool: ...


def over_limit(runs: Iterable[GuestRun], owner: str) -> bool:
    """Whether too many replies are being written to start another one."""
    active = [run.owner for run in runs if run.active]
    return len(active) >= MAX_ACTIVE or active.count(owner) >= MAX_ACTIVE_PER_GUEST


def threads_to_forget(runs: Iterable[GuestRun], now: float | None = None) -> set[UUID]:
    """Conversations that are old, or the oldest ones beyond the limits. One that is running always stays."""
    now = time.monotonic() if now is None else now
    threads: dict[UUID, list[GuestRun]] = {}
    for run in runs:
        threads.setdefault(run.thread, []).append(run)
    idle = {
        thread: max(run.touched for run in items)
        for thread, items in threads.items()
        if not any(run.active for run in items)
    }
    forget = {thread for thread, touched in idle.items() if now - touched > KEEP_SECONDS}
    total = 0
    per_guest: dict[str, int] = {}
    # Keep the newest conversations first. A running one counts as the newest.
    for thread, items in sorted(threads.items(), key=lambda item: -idle.get(item[0], now + 1)):
        if thread in forget:
            continue
        owner = items[0].owner
        total += len(items)
        per_guest[owner] = per_guest.get(owner, 0) + len(items)
        if thread in idle and (total > MAX_RUNS or per_guest[owner] > MAX_RUNS_PER_GUEST):
            forget.add(thread)
            total -= len(items)
            per_guest[owner] -= len(items)
    return forget
