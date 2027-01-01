"""Exercise OIDC sign-in against an in-process provider with real signatures."""

import asyncio
import base64
import hashlib
import json
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from jwt.algorithms import RSAAlgorithm

from apps.api.fastapi import auth, main, oidc
from apps.api.fastapi.main import app

ISSUER = "https://id.example.com/realms/team"
ENV = {
    "AGENT_OIDC_ENABLED": "true",
    "AGENT_OIDC_ISSUER": ISSUER,
    "AGENT_OIDC_CLIENT_ID": "agent-web",
    "AGENT_OIDC_CLIENT_SECRET": "s3cret/+",
    "AGENT_OIDC_REDIRECT_URI": "https://agent.example.com/api/auth/oidc/callback",
    "AGENT_OIDC_LABEL": "Example ID",
}
HTTPS = {"x-forwarded-proto": "https"}


class Provider:
    """The parts of an identity provider that the API talks to."""

    def __init__(self):
        self.keys = {}
        self.rotate("key-1")
        self.claims = {
            "sub": "user-1", "preferred_username": "alice",
            "email": "alice@example.com", "email_verified": True,
        }
        self.overrides = {}
        self.profile = None
        self.issuer = ISSUER
        self.algorithm = "RS256"
        self.requests = []
        self.challenge = self.nonce = ""

    def rotate(self, kid):
        self.kid = kid
        self.keys = {kid: rsa.generate_private_key(public_exponent=65537, key_size=2048)}

    def authorize(self, location):
        query = {name: values[0] for name, values in parse_qs(urlsplit(location).query).items()}
        assert query["response_type"] == "code" and query["code_challenge_method"] == "S256"
        assert query["redirect_uri"] == ENV["AGENT_OIDC_REDIRECT_URI"]
        self.challenge, self.nonce = query["code_challenge"], query["nonce"]
        return query["state"]

    def id_token(self):
        now = int(time.time())
        claims = {
            "iss": ISSUER, "aud": "agent-web", "iat": now, "exp": now + 300, "nonce": self.nonce,
            **self.claims, **self.overrides,
        }
        key = "x" * 64 if self.algorithm == "HS256" else self.keys[self.kid]
        return jwt.encode(claims, key, algorithm=self.algorithm, headers={"kid": self.kid})

    def __call__(self, request):
        path = request.url.path.removeprefix("/realms/team")
        self.requests.append(path)
        if path == "/.well-known/openid-configuration":
            base = ISSUER
            return httpx.Response(200, json={
                "issuer": self.issuer, "authorization_endpoint": f"{base}/authorize",
                "token_endpoint": f"{base}/token", "jwks_uri": f"{base}/keys",
                "userinfo_endpoint": f"{base}/userinfo",
            })
        if path == "/keys":
            return httpx.Response(200, json={"keys": [
                {**json.loads(RSAAlgorithm.to_jwk(key.public_key())), "kid": kid, "use": "sig"}
                for kid, key in self.keys.items()
            ]})
        if path == "/token":
            form = {name: values[0] for name, values in parse_qs(request.content.decode()).items()}
            digest = hashlib.sha256(form["code_verifier"].encode()).digest()
            assert base64.urlsafe_b64encode(digest).rstrip(b"=").decode() == self.challenge
            pair = base64.b64decode(request.headers["authorization"].removeprefix("Basic ")).decode()
            assert pair == "agent-web:s3cret%2F%2B"
            if form["code"] != "good":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"id_token": self.id_token(), "access_token": "at"})
        if path == "/userinfo":
            return httpx.Response(200, json=self.profile or {})
        return httpx.Response(404)


@pytest.fixture
def provider(monkeypatch):
    for name in ("AGENT_USER_TOKENS", "AGENT_API_TOKEN", "AGENT_SIDECAR_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(auth, "_plugins", {})
    monkeypatch.setattr(app.router, "routes", list(app.router.routes))
    return Provider()


def enable(provider, **env):
    settings = oidc.load_settings({**ENV, **env})
    assert settings is not None
    oidc.install(app, settings, lambda: main.store, httpx.MockTransport(provider))


def browser(**kwargs):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://agent.example.com",
        headers=HTTPS, **kwargs,
    )


async def sign_in(api, provider, *, code="good", return_to="/", **answer):
    started = await api.get("/auth/oidc/login", params={"return_to": return_to})
    assert started.status_code == 303
    state = provider.authorize(started.headers["location"])
    return await api.get("/auth/oidc/callback", params={"code": code, "state": state, **answer})


def run(scenario):
    async def main_():
        async with app.router.lifespan_context(app), browser() as api:
            await scenario(api)

    asyncio.run(main_())


def test_disabled_by_default_adds_no_routes_or_methods(provider):
    assert oidc.load_settings({}) is None
    assert oidc.load_settings({**ENV, "AGENT_OIDC_ENABLED": "false"}) is None
    assert oidc.load_settings({**ENV, "AGENT_SIDECAR_TOKEN": "desktop"}) is None

    async def scenario(api):
        assert (await api.get("/auth/oidc/login")).status_code == 404
        info = (await api.get("/providers/default")).json()
        assert info["auth_required"] is False and info["sign_in_methods"] == []

    run(scenario)


@pytest.mark.parametrize(("change", "message"), [
    ({"AGENT_OIDC_ENABLED": "ture"}, "true or false"),
    ({"AGENT_OIDC_ISSUER": ""}, "AGENT_OIDC_ISSUER"),
    ({"AGENT_OIDC_ISSUER": "http://id.example.com"}, "https"),
    ({"AGENT_OIDC_REDIRECT_URI": "https://agent.example.com/"}, "must end with"),
    ({"AGENT_OIDC_ALLOWED_USERS": "example.com"}, "user@example.com"),
    ({"AGENT_OIDC_SESSION_HOURS": "0"}, "SESSION_HOURS"),
])
def test_incomplete_configuration_is_rejected(change, message):
    with pytest.raises(ValueError, match=message):
        oidc.load_settings({**ENV, **change})


def test_sign_in_creates_a_private_session_that_sign_out_revokes(provider):
    enable(provider)

    async def scenario(api):
        info = (await api.get("/providers/default")).json()
        assert info["auth_required"] is True and info["authenticated"] is False
        assert info["sign_in_methods"] == [{"id": "oidc", "label": "Example ID", "url": "/auth/oidc/login"}]
        assert (await api.get("/sessions")).status_code == 401
        assert (await api.get("/sessions", headers={"Authorization": "Bearer guess"})).status_code == 401

        done = await sign_in(api, provider, return_to="/sessions/abc?x=1")
        assert done.status_code == 303 and done.headers["location"] == "/sessions/abc?x=1"
        cookies = done.headers.get_list("set-cookie")
        session = next(item for item in cookies if item.startswith("agent_session="))
        assert "HttpOnly" in session and "; Secure" in session and "Max-Age=43200" in session
        assert oidc.FLOW_COOKIE not in api.cookies
        assert (await api.get("/sessions")).json()["user"] == "alice"

        # The same account keeps its data after a rename, and another account cannot see it.
        first = await auth.resolve_principal(_request(api), main.store)
        provider.claims["preferred_username"] = "alice.smith"
        await sign_in(api, provider)
        renamed = await auth.resolve_principal(_request(api), main.store)
        assert renamed.owner == first.owner and renamed.user == "alice.smith"
        provider.claims["sub"] = "user-2"
        await sign_in(api, provider)
        assert (await auth.resolve_principal(_request(api), main.store)).owner != first.owner

        await api.post("/auth/logout")
        assert (await api.get("/sessions")).status_code == 401

    run(scenario)


def _request(api):
    from fastapi import Request

    cookie = f"agent_session={api.cookies['agent_session']}"
    return Request({"type": "http", "headers": [(b"cookie", cookie.encode())]})


def test_session_expires_on_the_server(provider, monkeypatch):
    enable(provider, AGENT_OIDC_SESSION_HOURS="1")

    async def scenario(api):
        await sign_in(api, provider)
        headers = {"cookie": f"agent_session={api.cookies['agent_session']}"}
        api.cookies.clear()
        now = time.time()
        monkeypatch.setattr("apps.api.fastapi.run_state.time.time", lambda: now + 3590)
        assert (await api.get("/sessions", headers=headers)).status_code == 200
        monkeypatch.setattr("apps.api.fastapi.run_state.time.time", lambda: now + 3610)
        assert (await api.get("/sessions", headers=headers)).status_code == 401

    run(scenario)


@pytest.mark.parametrize("overrides", [
    {"iss": "https://evil.example.com"},
    {"aud": "another-client"},
    {"nonce": "replayed"},
    {"exp": 1},
    {"azp": "another-client"},
])
def test_untrusted_id_token_is_refused(provider, overrides):
    enable(provider)
    provider.overrides = overrides

    async def scenario(api):
        done = await sign_in(api, provider)
        assert done.headers["location"] == "/?signin_error=failed"
        assert "agent_session" not in api.cookies

    run(scenario)


def test_forged_signatures_are_refused_and_rotated_keys_are_loaded(provider, monkeypatch):
    enable(provider)

    async def scenario(api):
        provider.algorithm = "HS256"
        assert "failed" in (await sign_in(api, provider)).headers["location"]
        provider.algorithm = "RS256"
        assert (await sign_in(api, provider)).headers["location"] == "/"

        # Same key ID, different private key.
        published = dict(provider.keys)
        provider.rotate("key-1")
        forged, provider.keys = provider.keys, published
        monkeypatch.setattr(provider, "id_token", _signed_with(provider, forged["key-1"]))
        assert "failed" in (await sign_in(api, provider)).headers["location"]

    run(scenario)


def _signed_with(provider, key):
    original = provider.id_token

    def forge():
        published, provider.keys = provider.keys, {provider.kid: key}
        try:
            return original()
        finally:
            provider.keys = published

    return forge


def test_new_signing_key_is_fetched_after_the_refresh_pause(provider, monkeypatch):
    enable(provider)

    async def scenario(api):
        await sign_in(api, provider)
        provider.rotate("key-2")
        assert "failed" in (await sign_in(api, provider)).headers["location"]
        assert provider.requests.count("/keys") == 1
        monkeypatch.setattr(oidc, "KEY_REFRESH_SECONDS", 0)
        assert (await sign_in(api, provider)).headers["location"] == "/"
        assert provider.requests.count("/keys") == 2

    run(scenario)


def test_callback_must_match_the_browser_that_started_it(provider):
    enable(provider)

    async def scenario(api):
        started = await api.get("/auth/oidc/login")
        state = provider.authorize(started.headers["location"])
        async with browser() as other:
            stolen = await other.get("/auth/oidc/callback", params={"code": "good", "state": state})
            assert stolen.headers["location"] == "/?signin_error=expired"
        wrong = await api.get("/auth/oidc/callback", params={"code": "good", "state": "other"})
        assert wrong.headers["location"] == "/?signin_error=expired"
        for value in ("%%%", base64.urlsafe_b64encode(b"5").decode()):
            broken = await api.get(
                "/auth/oidc/callback", params={"state": state}, headers={"cookie": f"{oidc.FLOW_COOKIE}={value}"}
            )
            assert broken.headers["location"] == "/?signin_error=expired"
        assert "/token" not in provider.requests

        denied = await sign_in(api, provider, return_to="/sessions/abc?x=1", error="access_denied")
        assert denied.headers["location"] == "/sessions/abc?x=1&signin_error=denied"
        assert "failed" in (await sign_in(api, provider, code="used")).headers["location"]
        assert "failed" in (await sign_in(api, provider, iss="https://other.example.com")).headers["location"]

    run(scenario)


@pytest.mark.parametrize(("claims", "location"), [
    ({}, "/"),
    ({"email": "bob@partner.example"}, "/"),
    ({"email": "eve@partner.example"}, "/?signin_error=not_allowed"),
    ({"email_verified": False}, "/?signin_error=not_allowed"),
    ({"email": "alice@example.com.evil.test"}, "/?signin_error=not_allowed"),
])
def test_allowlist_accepts_only_verified_addresses(provider, claims, location):
    enable(provider, AGENT_OIDC_ALLOWED_USERS="@example.com, Bob@Partner.example")
    provider.claims.update(claims)

    async def scenario(api):
        assert (await sign_in(api, provider)).headers["location"] == location

    run(scenario)


def test_profile_comes_from_userinfo_when_the_id_token_has_none(provider):
    enable(provider, AGENT_OIDC_ALLOWED_USERS="@example.com")
    provider.claims = {"sub": "user-1"}

    async def scenario(api):
        provider.profile = {"sub": "someone-else", "email": "a@example.com", "email_verified": True}
        assert "failed" in (await sign_in(api, provider)).headers["location"]
        provider.profile["sub"] = "user-1"
        assert (await sign_in(api, provider)).headers["location"] == "/"
        assert (await api.get("/sessions")).json()["user"] == "a@example.com"

    run(scenario)


def test_provider_must_match_the_configured_issuer(provider):
    enable(provider)
    provider.issuer = ISSUER + "/"

    async def scenario(api):
        started = await api.get("/auth/oidc/login")
        assert started.headers["location"] == "/?signin_error=failed"

    run(scenario)


def test_access_tokens_keep_working_next_to_oidc(provider, monkeypatch):
    monkeypatch.setenv("AGENT_USER_TOKENS", "ci=token-ci")
    enable(provider)

    async def scenario(api):
        info = (await api.get("/providers/default")).json()
        assert [method["id"] for method in info["sign_in_methods"]] == ["oidc", "token"]
        bearer = {"Authorization": "Bearer token-ci"}
        assert (await api.get("/sessions", headers=bearer)).json()["user"] == "ci"
        await sign_in(api, provider)
        assert (await api.get("/sessions")).json()["user"] == "alice"

        # Turning OIDC off also ends the sessions that it created.
        auth._plugins.clear()
        assert (await api.get("/sessions")).status_code == 401

    run(scenario)


def test_oidc_satisfies_the_production_auth_requirement(provider, monkeypatch):
    monkeypatch.setenv("AGENT_REQUIRE_AUTH", "1")
    enable(provider)

    async def scenario(api):
        assert (await api.get("/health")).status_code == 200

    run(scenario)


def test_token_auth_env_flag_blocks_all_token_access(provider, monkeypatch):
    monkeypatch.setenv("AGENT_USER_TOKENS", "ci=token-ci")
    monkeypatch.setenv("AGENT_REQUIRE_AUTH", "1")
    enable(provider)

    async def scenario(api):
        # Issue a valid token session cookie first while token auth is still enabled.
        login = await api.post("/auth/session", json={"token": "token-ci"})
        assert login.status_code == 200
        assert (await api.get("/sessions")).json()["user"] == "ci"

        # Disabling token auth blocks the login route, Bearer headers, and existing token cookies.
        monkeypatch.setenv("AGENT_TOKEN_AUTH_ENABLED", "false")
        info = (await api.get("/providers/default")).json()
        assert [method["id"] for method in info["sign_in_methods"]] == ["oidc"]
        assert (await api.post("/auth/session", json={"token": "token-ci"})).status_code == 409
        assert (
            await api.get("/sessions", headers={"Authorization": "Bearer token-ci"})
        ).status_code == 401
        assert (await api.get("/sessions")).status_code == 401

        # OIDC sign-in keeps working when token auth is disabled.
        await sign_in(api, provider)
        assert (await api.get("/sessions")).json()["user"] == "alice"

    run(scenario)

    # Without another sign-in method, AGENT_REQUIRE_AUTH still fails closed at startup.
    auth._plugins.clear()
    monkeypatch.setenv("AGENT_TOKEN_AUTH_ENABLED", "0")
    with pytest.raises(RuntimeError, match="AGENT_USER_TOKENS"):
        run(lambda api: api.get("/health"))


@pytest.mark.parametrize("path", [
    "//evil.test", "/\\evil.test", "https://evil.test", "/a\\b", "/\t/evil.test", "", "/" + "a" * 1024,
])
def test_return_path_stays_on_this_site(path):
    assert oidc.safe_return_path(path) == "/"
