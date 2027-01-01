"""Per-user principal resolution, bearer token verification, and isolated browser sessions."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from dataclasses import dataclass, replace

from fastapi import HTTPException, Request, Response

SESSION_COOKIE = "agent_session"
LEGACY_SESSION_COOKIE = "orbit_session"
SESSION_MAX_AGE = 60 * 60 * 24 * 90
_COOKIE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_SAFE_USER = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_FALSEY = {"0", "false", "no", "off"}


@dataclass(frozen=True)
class Principal:
    owner: str
    user: str | None = None
    authenticated: bool = True
    auth_required: bool = False


@dataclass(frozen=True)
class SignInMethod:
    """One way to sign in. Sessions created by a plugin belong to owners named '<id>:...'."""

    id: str
    label: str = ""
    # Path that starts the sign-in in the browser. Empty for the access token form.
    url: str = ""


_plugins: dict[str, SignInMethod] = {}


def register_sign_in(method: SignInMethod) -> None:
    _plugins[method.id] = method


def sign_in_methods() -> list[SignInMethod]:
    """Return the enabled methods. The API requires sign-in when there is at least one."""
    return [*_plugins.values(), *([SignInMethod("token")] if configured_tokens() else [])]


def token_digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def token_auth_enabled() -> bool:
    """Return whether access-token sign-in and Bearer tokens are allowed on this server."""
    return os.getenv("AGENT_TOKEN_AUTH_ENABLED", "").strip().lower() not in _FALSEY


def configured_tokens() -> dict[str, str]:
    """Parse AGENT_USER_TOKENS (JSON object or 'alice=secret,bob=secret') and AGENT_API_TOKEN."""
    if not token_auth_enabled():
        return {}
    mapping: dict[str, str] = {}
    raw_users = os.getenv("AGENT_USER_TOKENS", "").strip()
    if raw_users:
        if raw_users.startswith("{"):
            parsed = json.loads(raw_users)
            if not isinstance(parsed, dict):
                raise ValueError("AGENT_USER_TOKENS JSON must be an object.")
            for user, secret in parsed.items():
                name = str(user).strip()
                tok = str(secret).strip()
                if not _SAFE_USER.fullmatch(name) or not tok:
                    raise ValueError(f"Invalid user entry in AGENT_USER_TOKENS: {name!r}")
                mapping[name] = tok
        else:
            for item in raw_users.split(","):
                entry = item.strip()
                if not entry:
                    continue
                sep = "=" if "=" in entry else ":"
                name, part_sep, tok = entry.partition(sep)
                name, tok = name.strip(), tok.strip()
                if not part_sep or not _SAFE_USER.fullmatch(name) or not tok:
                    raise ValueError("AGENT_USER_TOKENS entries must look like 'user=token'.")
                mapping[name] = tok
    single = os.getenv("AGENT_API_TOKEN", "").strip()
    if single and "owner" not in mapping:
        mapping["owner"] = single
    return mapping


def match_configured_token(provided: str, tokens: dict[str, str]) -> str | None:
    matched: str | None = None
    provided_bytes = provided.encode("utf-8")
    for username, expected in tokens.items():
        if secrets.compare_digest(provided_bytes, expected.encode("utf-8")):
            matched = username
    return matched


def bearer_token(request: Request) -> str | None:
    header = request.headers.get("authorization", "").strip()
    if not header:
        return None
    scheme, _, credentials = header.partition(" ")
    if scheme.lower() != "bearer" or not credentials.strip():
        return ""
    return credentials.strip()


def is_secure_request(request: Request) -> bool:
    proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or proto == "https"


def read_session_cookie(request: Request) -> str:
    return (
        request.cookies.get(SESSION_COOKIE, "").strip()
        or request.cookies.get(LEGACY_SESSION_COOKIE, "").strip()
    )


def set_session_cookie(
    response: Response, request: Request, raw_token: str, max_age: int = SESSION_MAX_AGE
) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=raw_token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=is_secure_request(request),
        path="/",
    )
    if request.cookies.get(LEGACY_SESSION_COOKIE):
        response.delete_cookie(
            key=LEGACY_SESSION_COOKIE,
            httponly=True,
            samesite="lax",
            secure=is_secure_request(request),
            path="/",
        )


def clear_session_cookie(response: Response, request: Request) -> None:
    for cookie_name in (SESSION_COOKIE, LEGACY_SESSION_COOKIE):
        response.delete_cookie(
            key=cookie_name,
            httponly=True,
            samesite="lax",
            secure=is_secure_request(request),
            path="/",
        )


async def resolve_principal(request: Request, store) -> Principal:
    if os.getenv("AGENT_SIDECAR_TOKEN"):
        return Principal(owner="desktop", user="desktop", authenticated=True, auth_required=True)

    tokens = configured_tokens()
    bearer = bearer_token(request)
    cookie = read_session_cookie(request)

    if sign_in_methods():
        if bearer is not None:
            user = match_configured_token(bearer, tokens) if bearer else None
            if user:
                return Principal(owner=f"user:{user}", user=user, authenticated=True, auth_required=True)
            return Principal(owner="", user=None, authenticated=False, auth_required=True)
        if cookie and _COOKIE_PATTERN.fullmatch(cookie) and store is not None:
            saved = await store.get_user_session(token_digest(cookie))
            if saved is not None:
                owner, username = saved
                method = owner.partition(":")[0]
                if method in _plugins or (method == "user" and username in tokens):
                    return Principal(owner=owner, user=username, authenticated=True, auth_required=True)
        return Principal(owner="", user=None, authenticated=False, auth_required=True)

    if bearer:
        digest = token_digest(bearer)[:32]
        return Principal(owner=f"bearer:{digest}", user=None, authenticated=True, auth_required=False)
    if cookie and _COOKIE_PATTERN.fullmatch(cookie):
        digest = token_digest(cookie)[:32]
        return Principal(owner=f"session:{digest}", user=None, authenticated=True, auth_required=False)
    return Principal(owner="default", user=None, authenticated=True, auth_required=False)


async def require_principal(request: Request, store) -> Principal:
    principal = await resolve_principal(request, store)
    if not principal.authenticated:
        raise HTTPException(
            401,
            "Authentication required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return principal


# The Gallery Tests tab keeps its runs under a separate owner, so they never mix with the user's work.
TEST_WORKSPACE = "tests"


def is_test_owner(owner: str) -> bool:
    return owner.startswith(f"{TEST_WORKSPACE}|")


async def workspace_principal(request: Request, store) -> Principal:
    """The caller, or the caller's own test workspace when X-Agent-Workspace asks for it."""
    principal = await require_principal(request, store)
    workspace = request.headers.get("x-agent-workspace")
    if not workspace:
        return principal
    if workspace != TEST_WORKSPACE:
        raise HTTPException(422, "Unknown workspace.")
    return replace(principal, owner=f"{TEST_WORKSPACE}|{principal.owner}")


def ensure_browser_principal(
    request: Request, response: Response, principal: Principal
) -> Principal:
    """Assign an isolated HttpOnly cookie principal to unauthenticated browser sessions."""
    if not principal.auth_required and not request.cookies.get(SESSION_COOKIE):
        legacy = request.cookies.get(LEGACY_SESSION_COOKIE, "").strip()
        if legacy and _COOKIE_PATTERN.fullmatch(legacy):
            set_session_cookie(response, request, legacy)
            return principal
    if principal.auth_required or principal.owner != "default":
        return principal
    raw = secrets.token_urlsafe(32)
    set_session_cookie(response, request, raw)
    digest = token_digest(raw)[:32]
    return Principal(owner=f"session:{digest}", user=None, authenticated=True, auth_required=False)
