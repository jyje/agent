"""Optional OpenID Connect sign-in. Nothing here runs unless AGENT_OIDC_ENABLED is set."""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import secrets
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import quote, urlencode, urlsplit

import httpx
import jwt
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import RedirectResponse

from .auth import (
    SignInMethod,
    is_secure_request,
    register_sign_in,
    set_session_cookie,
    token_digest,
)

logger = logging.getLogger(__name__)

METHOD_ID = "oidc"
CALLBACK_PATH = "/auth/oidc/callback"
FLOW_COOKIE = "agent_oidc_flow"
FLOW_MAX_AGE = 600
CACHE_SECONDS = 3600
KEY_REFRESH_SECONDS = 30
# Only signatures made with the provider's private key. A shared secret or "none" is never accepted.
ALGORITHMS = ("RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512", "EdDSA")
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}


class SessionStore(Protocol):
    async def create_user_session(
        self, token_hash: str, owner: str, username: str, expires_at: float | None = None
    ) -> None: ...


class OidcError(Exception):
    """The provider's answer cannot be trusted or used."""


def _flag(value: str) -> bool:
    """Reject unknown values, because a typo must not leave the server open."""
    cleaned = value.strip().lower()
    if cleaned in {"1", "true", "yes", "on"}:
        return True
    if cleaned in {"", "0", "false", "no", "off"}:
        return False
    raise ValueError(f"AGENT_OIDC_ENABLED must be true or false, not {value!r}.")


def _secure_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in LOOPBACK_HOSTS)


@dataclass(frozen=True)
class OidcSettings:
    issuer: str
    client_id: str
    redirect_uri: str
    client_secret: str = ""
    label: str = "SSO"
    allowed_users: frozenset[str] = frozenset()
    session_seconds: int = 12 * 3600

    def allows(self, claims: Mapping[str, object]) -> bool:
        """An empty allowlist admits every account that the provider signs in."""
        if not self.allowed_users:
            return True
        email = str(claims.get("email") or "").strip().lower()
        verified = claims.get("email_verified") in (True, "true")
        if not verified or "@" not in email:
            return False
        return email in self.allowed_users or "@" + email.rpartition("@")[2] in self.allowed_users


def load_settings(env: Mapping[str, str] = os.environ) -> OidcSettings | None:
    """Return None when OIDC is off. Raise ValueError when it is on but incomplete."""

    def read(name: str) -> str:
        return env.get(f"AGENT_OIDC_{name}", "").strip()

    # The desktop app starts its own API with a private token, so it has no sign-in page.
    if not _flag(read("ENABLED")) or env.get("AGENT_SIDECAR_TOKEN"):
        return None
    missing = [name for name in ("ISSUER", "CLIENT_ID", "REDIRECT_URI") if not read(name)]
    if missing:
        raise ValueError("OIDC sign-in needs " + ", ".join(f"AGENT_OIDC_{name}" for name in missing) + ".")
    for name in ("ISSUER", "REDIRECT_URI"):
        if not _secure_url(read(name)):
            raise ValueError(f"AGENT_OIDC_{name} must use https, or http on localhost.")
    if not urlsplit(read("REDIRECT_URI")).path.endswith(CALLBACK_PATH):
        raise ValueError(f"AGENT_OIDC_REDIRECT_URI must end with {CALLBACK_PATH}.")
    allowed = frozenset(item.strip().lower() for item in read("ALLOWED_USERS").split(",") if item.strip())
    if any("@" not in item or item.endswith("@") for item in allowed):
        raise ValueError("AGENT_OIDC_ALLOWED_USERS entries must look like user@example.com or @example.com.")
    try:
        hours = float(read("SESSION_HOURS") or 12)
    except ValueError:
        hours = 0
    if not 0 < hours <= 24 * 90:
        raise ValueError("AGENT_OIDC_SESSION_HOURS must be a number from 0 to 2160.")
    return OidcSettings(
        issuer=read("ISSUER"),
        client_id=read("CLIENT_ID"),
        redirect_uri=read("REDIRECT_URI"),
        client_secret=read("CLIENT_SECRET"),
        label=read("LABEL")[:64] or "SSO",
        allowed_users=allowed,
        session_seconds=int(hours * 3600),
    )


class OidcClient:
    """Talk to one provider. Metadata and keys are cached, and nothing is stored per user."""

    def __init__(self, settings: OidcSettings, transport: httpx.AsyncBaseTransport | None = None):
        self.settings = settings
        self._transport = transport
        self._metadata: dict = {}
        self._metadata_at = 0.0
        self._keys: jwt.PyJWKSet | None = None
        self._keys_at = 0.0

    async def _json(self, method: str, url: str, **options) -> dict:
        try:
            async with httpx.AsyncClient(timeout=10, transport=self._transport) as client:
                response = await client.request(method, url, **options)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as error:
            raise OidcError(f"{urlsplit(url).path} returned HTTP {error.response.status_code}") from error
        except (httpx.HTTPError, ValueError) as error:
            raise OidcError(f"{urlsplit(url).path} failed: {type(error).__name__}") from error
        if not isinstance(data, dict):
            raise OidcError(f"{urlsplit(url).path} did not return an object")
        return data

    async def metadata(self) -> dict:
        if self._metadata and time.monotonic() - self._metadata_at < CACHE_SECONDS:
            return self._metadata
        data = await self._json(
            "GET", self.settings.issuer.rstrip("/") + "/.well-known/openid-configuration"
        )
        if data.get("issuer") != self.settings.issuer:
            raise OidcError(f"The provider calls itself {data.get('issuer')!r}. Set AGENT_OIDC_ISSUER to match.")
        for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not _secure_url(str(data.get(name) or "")):
                raise OidcError(f"The provider metadata has no usable {name}")
        self._metadata, self._metadata_at = data, time.monotonic()
        return data

    async def authorization_url(self, state: str, nonce: str, verifier: str) -> str:
        endpoint = (await self.metadata())["authorization_endpoint"]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=")
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.settings.client_id,
                "redirect_uri": self.settings.redirect_uri,
                "scope": "openid profile email",
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge.decode(),
                "code_challenge_method": "S256",
            }
        )
        return endpoint + ("&" if urlsplit(endpoint).query else "?") + query

    async def claims(self, code: str, nonce: str, verifier: str) -> dict:
        """Exchange the code and return the verified identity."""
        metadata = await self.metadata()
        settings = self.settings
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.redirect_uri,
            "code_verifier": verifier,
        }
        headers = {"Accept": "application/json"}
        supported = metadata.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
        if settings.client_secret and "client_secret_basic" in supported:
            pair = f"{quote(settings.client_id, safe='')}:{quote(settings.client_secret, safe='')}"
            headers["Authorization"] = "Basic " + base64.b64encode(pair.encode()).decode()
        else:
            form["client_id"] = settings.client_id
            if settings.client_secret:
                form["client_secret"] = settings.client_secret
        tokens = await self._json("POST", metadata["token_endpoint"], data=form, headers=headers)
        claims = await self._verify(str(tokens.get("id_token") or ""), nonce)
        # Some providers keep the profile out of the ID token.
        if not claims.get("email") and metadata.get("userinfo_endpoint") and tokens.get("access_token"):
            endpoint = str(metadata["userinfo_endpoint"])
            if not _secure_url(endpoint):
                raise OidcError("The provider metadata has no usable userinfo_endpoint")
            profile = await self._json(
                "GET", endpoint, headers={"Authorization": f"Bearer {tokens['access_token']}"}
            )
            if profile.get("sub") != claims["sub"]:
                raise OidcError("The user profile belongs to another account")
            claims = {**profile, **claims}
        return claims

    async def _signing_key(self, kid: str | None) -> jwt.PyJWK:
        for _ in range(2):
            age = time.monotonic() - self._keys_at
            if self._keys is not None and age < CACHE_SECONDS:
                keys = [key for key in self._keys.keys if key.public_key_use in (None, "sig")]
                matches = [key for key in keys if kid is None or key.key_id == kid]
                if len(matches) == 1:
                    return matches[0]
                # An unknown key usually means rotation. Do not ask the provider again too soon.
                if age < KEY_REFRESH_SECONDS:
                    break
            data = await self._json("GET", (await self.metadata())["jwks_uri"])
            self._keys, self._keys_at = jwt.PyJWKSet.from_dict(data), time.monotonic()
        raise OidcError("The provider has no single matching signing key")

    async def _verify(self, token: str, nonce: str) -> dict:
        try:
            header = jwt.get_unverified_header(token)
            if header.get("alg") not in ALGORITHMS:
                raise OidcError("The ID token uses an unsupported algorithm")
            key = await self._signing_key(header.get("kid"))
            claims = jwt.decode(
                token,
                key,
                algorithms=[header["alg"]],
                audience=self.settings.client_id,
                issuer=self.settings.issuer,
                leeway=60,
                options={"require": ["iss", "sub", "aud", "exp", "iat"]},
            )
        except jwt.PyJWTError as error:
            raise OidcError(f"The ID token is not valid: {type(error).__name__}") from error
        if not secrets.compare_digest(str(claims.get("nonce") or "").encode(), nonce.encode()):
            raise OidcError("The ID token belongs to another sign-in")
        if claims.get("azp", self.settings.client_id) != self.settings.client_id:
            raise OidcError("The ID token was issued to another client")
        return claims


def safe_return_path(value: str) -> str:
    """Only return to a page of this site."""
    if len(value) > 1024 or not re.fullmatch(r"/(?![/\\])[^\s\\\x00-\x1f\x7f]*", value):
        return "/"
    return value


def display_name(claims: Mapping[str, object]) -> str:
    for name in ("preferred_username", "email", "name", "sub"):
        if value := str(claims.get(name) or "").strip():
            return value[:64]
    return "user"


def build_router(client: OidcClient, get_store: Callable[[], SessionStore]) -> APIRouter:
    router = APIRouter(prefix="/auth/oidc")
    settings = client.settings

    def redirect(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303, headers={"Cache-Control": "no-store"})

    def finish(request: Request, url: str) -> RedirectResponse:
        response = redirect(url)
        response.delete_cookie(
            FLOW_COOKIE, path="/", httponly=True, samesite="lax", secure=is_secure_request(request)
        )
        return response

    def fail(request: Request, reason: str, return_to: str = "/") -> RedirectResponse:
        path = safe_return_path(return_to)
        return finish(request, path + ("&" if "?" in path else "?") + urlencode({"signin_error": reason}))

    @router.get("/login")
    async def login(request: Request, return_to: str = "/") -> RedirectResponse:
        state, nonce, verifier = (secrets.token_urlsafe(32) for _ in range(3))
        try:
            url = await client.authorization_url(state, nonce, verifier)
        except OidcError as error:
            logger.warning("OIDC sign-in could not start: %s", error)
            return fail(request, "failed", return_to)
        flow = json.dumps([state, nonce, verifier, safe_return_path(return_to)])
        response = redirect(url)
        # The browser carries the pending sign-in, so any API replica can finish it.
        response.set_cookie(
            FLOW_COOKIE,
            base64.urlsafe_b64encode(flow.encode()).decode(),
            max_age=FLOW_MAX_AGE,
            path="/",
            httponly=True,
            samesite="lax",
            secure=is_secure_request(request),
        )
        return response

    @router.get("/callback")
    async def callback(
        request: Request, code: str = "", state: str = "", error: str = "", iss: str = ""
    ) -> RedirectResponse:
        try:
            raw_flow = base64.urlsafe_b64decode(request.cookies.get(FLOW_COOKIE, ""))
            expected, nonce, verifier, return_to = map(str, json.loads(raw_flow))
        except (TypeError, ValueError):
            return fail(request, "expired")
        if not secrets.compare_digest(expected.encode(), state.encode()):
            return fail(request, "expired")
        if error:
            logger.warning("OIDC provider refused the sign-in: %r", error[:100])
            return fail(request, "denied" if error == "access_denied" else "failed", return_to)
        try:
            if iss and iss != settings.issuer:
                raise OidcError("The answer came from another provider")
            claims = await client.claims(code, nonce, verifier)
        except OidcError as failure:
            logger.warning("OIDC sign-in failed: %s", failure)
            return fail(request, "failed", return_to)
        if not settings.allows(claims):
            logger.warning("OIDC account is not on the allowlist")
            return fail(request, "not_allowed", return_to)
        # The issuer and subject identify the account. Names and emails can change.
        identity = token_digest(json.dumps([settings.issuer, claims["sub"]]))[:32]
        raw_cookie = secrets.token_urlsafe(32)
        await get_store().create_user_session(
            token_digest(raw_cookie),
            f"{METHOD_ID}:{identity}",
            display_name(claims),
            expires_at=time.time() + settings.session_seconds,
        )
        response = finish(request, safe_return_path(return_to))
        set_session_cookie(response, request, raw_cookie, max_age=settings.session_seconds)
        return response

    return router


def install(
    app: FastAPI,
    settings: OidcSettings,
    get_store: Callable[[], SessionStore],
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Add the routes and offer OIDC on the sign-in page."""
    app.include_router(build_router(OidcClient(settings, transport), get_store))
    register_sign_in(SignInMethod(METHOD_ID, settings.label, "/auth/oidc/login"))
