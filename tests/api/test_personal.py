"""Exercise personal settings without paid or authenticated service calls."""

import asyncio
import json
import os

import httpx
import pytest

from apps.api.fastapi import session_model as models
from apps.api.fastapi.device_models import Reply
from apps.api.fastapi.main import app


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize("provider,name", [("nim", "nvidia/test-chat"), ("openai", "gpt-5-mini")])
def test_discovery_and_selection(monkeypatch, provider, name):
    key = "sk-local-discovery"

    async def catalog(self, url, headers, params=None):
        assert url == models.BASE[provider] + "/models"
        assert headers == {"Authorization": "Bearer " + key}
        names = [name, "text-embedding-3", "whisper", "gpt-image-1", "x\n"]
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": [{"id": n} for n in names]})

    monkeypatch.setattr(httpx.AsyncClient, "get", catalog)

    async def verify():
        async with client() as api:
            headers = {"x-agent-provider": provider, "x-agent-key": key, "x-agent-model": name}
            response = await api.post(f"/providers/{provider}/models", headers=headers)
            assert response.json() == {name: name}
            model = models.selected_model(response.request, False)
            assert model.model_name == name
            assert model.openai_api_base == models.BASE[provider]
            assert key not in str(model)

    asyncio.run(verify())


def test_anthropic_discovery_and_selection(monkeypatch):
    key = "sk-ant-local-discovery"
    name = "claude-test-chat"

    async def catalog(self, url, headers, params=None):
        assert url == models.BASE["anthropic"] + "/models"
        assert headers == {"x-api-key": key, "anthropic-version": models.ANTHROPIC_VERSION}
        data = [{"id": name, "display_name": "Claude Test"}, {"id": "other-model"}]
        return httpx.Response(200, request=httpx.Request("GET", url), json={"data": data})

    monkeypatch.setattr(httpx.AsyncClient, "get", catalog)

    async def verify():
        async with client() as api:
            headers = {"x-agent-provider": "anthropic", "x-agent-key": key, "x-agent-model": name}
            response = await api.post("/providers/anthropic/models", headers=headers)
            assert response.json() == {name: "Claude Test"}
            model = models.selected_model(response.request, False)
            assert models.model_label(model) == name
            assert key not in str(model)
            bad = await api.post("/providers/anthropic/models", headers={"x-agent-key": "sk-wrong"})
            assert bad.status_code == 422

    asyncio.run(verify())


@pytest.mark.parametrize("provider, via_cli", [("copilot", False), ("copilot", True), ("codex", True)])
def test_device_grant_and_chat(monkeypatch, provider, via_cli):
    class Account:
        closed = False

        async def login(self):
            if provider == "copilot":
                return "https://github.com/login/device", "test-code"
            return "https://auth.openai.com/test", "test-code"

        async def authorize(self):
            return None

        async def models(self):
            return {"chat-one": "Chat One"}

        async def complete(self, model, prompt):
            assert model == "chat-one" and "hello" in prompt and "count_words" in prompt
            return Reply(text="Device answer", tool="", arguments_json="{}")

        async def close(self):
            self.closed = True

    account = Account()

    async def start():
        return {"verification_uri": "https://github.com/login/device", "user_code": "test-code"}

    async def authorize(data):
        return account

    monkeypatch.setattr(models, "Codex", lambda: account)
    if via_cli:
        monkeypatch.delenv("GITHUB_COPILOT_CLIENT_ID", raising=False)
        monkeypatch.setattr(models, "Copilot", lambda: account)
    else:
        monkeypatch.setenv("GITHUB_COPILOT_CLIENT_ID", "test-client")
    monkeypatch.setattr(models, "github_login", start)
    monkeypatch.setattr(models, "github_authorize", authorize)

    async def verify():
        async with client() as api:
            grant = (await api.post(f"/providers/{provider}/device")).raise_for_status().json()
            headers = {"x-agent-provider": provider, "x-agent-key": grant["handle"], "x-agent-model": "chat-one"}
            await asyncio.sleep(0)
            assert (await api.post("/providers/device/status", headers=headers)).json() == {"chat-one": "Chat One"}
            body = {"kind": "chat", "prompt": "hello"}
            wrong = await api.post("/runs", headers={**headers, "x-agent-model": "other"}, json=body)
            assert wrong.status_code == 403
            run = (await api.post("/runs", headers=headers, json=body)).raise_for_status().json()
            path = "/runs/" + run["id"]
            stream = await api.get(path + "/events")
            assert grant["handle"] not in stream.text
            assert (await api.get(path)).json()["output"] == "Device answer"
            await api.post("/providers/device/disconnect", headers=headers)
            assert account.closed
            assert (await api.post("/runs", headers=headers, json=body)).status_code == 403

    asyncio.run(verify())


def test_no_model_trace_and_feedback(monkeypatch):
    monkeypatch.delenv("LANGFUSE_BASE_URL", raising=False)
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)

    async def verify():
        async with app.router.lifespan_context(app), client() as api:
            headers = {"x-agent-provider": "none"}
            body = {"kind": "chat", "prompt": "hello"}
            assert (await api.post("/runs", headers=headers, json=body)).status_code == 422
            body["kind"] = "pipeline"
            run = (await api.post("/runs", headers=headers, json=body)).raise_for_status().json()
            path = "/runs/" + run["id"]
            async with asyncio.timeout(5):
                while (await api.get(path)).json()["status"] == "running":
                    await asyncio.sleep(0.01)
            assert (await api.post(path + "/feedback", json={"value": 1})).status_code == 409
            (await api.post(path + "/resume", headers=headers, json={"approved": True})).raise_for_status()
            await api.get(path + "/events")
            assert (await api.post(path + "/feedback", json={"value": 2})).status_code == 422
            result = await api.post(path + "/feedback", json={"value": 0})
            assert result.json() == {"value": 0, "sync": "local"}
            trace = (await api.get(path + "/observability")).json()
            assert trace["trace"] == run["trace_id"] and len(trace["trace"]) == 32
            assert trace["session"] == run["thread_id"]
            spans = {s["name"]: s for s in trace["spans"]}
            assert spans["agent.run"]["parent"] == spans["POST /runs"]["id"]
            assert spans["agent.approval"]["parent"] == spans["agent.run"]["id"]
            assert spans["agent.feedback"]["parent"] == spans["agent.run"]["id"]
            assert "model.generate" not in spans

    asyncio.run(verify())


def test_device_login_failure_keeps_only_safe_stage(monkeypatch):
    class BrokenCatalog:
        async def login(self):
            return "https://github.com/login/device", "TEST-CODE"

        async def authorize(self):
            pass

        async def models(self):
            raise RuntimeError("sensitive provider payload")

        async def close(self):
            pass

    monkeypatch.setattr(models, "Copilot", BrokenCatalog)
    monkeypatch.delenv("GITHUB_COPILOT_CLIENT_ID", raising=False)

    async def verify():
        async with client() as api:
            handle = (await api.post("/providers/copilot/device")).json()["handle"]
            await asyncio.sleep(0)
            failure = await api.post("/providers/device/status", headers={"x-agent-key": handle})
            assert failure.status_code == 409
            assert "Model discovery" in failure.json()["detail"]
            assert "sensitive" not in failure.text
            assert handle not in models.grants

    asyncio.run(verify())


def test_incompatible_copilot_cli_is_reported_on_connect(monkeypatch):
    from apps.api.fastapi import session_model as models
    from apps.api.fastapi.device_models import IncompatibleCLI, check_cli_version

    for installed in ("1.0.112", "1.0.112-1", "1.1.0"):
        check_cli_version(installed, "1.0.112")
    check_cli_version("1.0.69", None)
    with pytest.raises(IncompatibleCLI):
        check_cli_version("1.0.69", "1.0.112")

    class OldCLI:
        async def login(self):
            return "https://github.com/login/device", "TEST-CODE"

        async def authorize(self):
            pass

        async def models(self):
            check_cli_version("1.0.69", "1.0.112")

        async def close(self):
            pass

    monkeypatch.setattr(models, "Copilot", OldCLI)
    monkeypatch.delenv("GITHUB_COPILOT_CLIENT_ID", raising=False)

    async def verify():
        async with client() as api:
            handle = (await api.post("/providers/copilot/device")).json()["handle"]
            await asyncio.sleep(0)
            failure = await api.post("/providers/device/status", headers={"x-agent-key": handle})
            assert failure.status_code == 409
            assert "copilot download-runtime" in failure.json()["detail"]

    asyncio.run(verify())


def test_copilot_prefers_the_runtime_built_for_the_sdk(tmp_path, monkeypatch):
    from apps.api.fastapi import device_models

    monkeypatch.setattr(device_models.shutil, "which", lambda name: "/usr/bin/copilot")
    monkeypatch.delenv("COPILOT_CLI_PATH", raising=False)
    monkeypatch.setenv("COPILOT_CLI_EXTRACT_DIR", str(tmp_path))
    assert device_models.copilot_runtime() == "/usr/bin/copilot"
    runtime = tmp_path / "prebuilds" / "any-platform" / "copilot-runtime"
    runtime.parent.mkdir(parents=True)
    runtime.touch()
    assert device_models.copilot_runtime() == str(runtime)
    # The runtime cannot sign in, so login still uses the CLI.
    assert device_models.copilot_cli() == "/usr/bin/copilot"
    monkeypatch.setenv("COPILOT_CLI_PATH", "/opt/copilot")
    assert device_models.copilot_runtime() == device_models.copilot_cli() == "/opt/copilot"


def test_incomplete_device_reply_is_requested_once_more():
    from apps.api.fastapi.device_models import DeviceModel, Reply

    function = {"name": "count_words", "description": "", "parameters": {"type": "object", "properties": {}}}
    usage = {"inputTokens": 10, "outputTokens": 2}

    class Backend:
        def __init__(self, *replies):
            self.replies = list(replies)

        async def complete(self, model, prompt):
            text, tool, arguments = self.replies.pop(0)
            return Reply.parse_reply(json.dumps({"text": text, "tool": tool, "arguments_json": arguments}), usage)

    def ask(*replies):
        backend = Backend(*replies)
        model = DeviceModel(backend=backend, model_name="test", functions=[function])
        return asyncio.run(model.ainvoke("hello")), backend.replies

    for blank in (("", "", ""), ("", "count_words", "")):
        message, unused = ask(blank, ("", "count_words", '{"text": "a b"}'), ("unused", "", ""))
        assert message.tool_calls[0]["args"] == {"text": "a b"}
        assert message.usage_metadata["total_tokens"] == 24
        assert len(unused) == 1
    message, unused = ask(("hi", "", ""), ("unused", "", ""))
    assert message.content == "hi" and len(unused) == 1
    with pytest.raises(json.JSONDecodeError):
        ask(("", "count_words", ""), ("", "count_words", ""))


def test_device_store_is_loopback_only(tmp_path, monkeypatch):
    from pathlib import Path
    from fastapi import HTTPException, Request
    from apps.api.fastapi.device_store import device_directory, write_private

    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.delenv("AGENT_SIDECAR_TOKEN", raising=False)
    scope = dict(type="http", client=("127.0.0.1", 44444), server=("127.0.0.1", 8000),
                 headers=[(b"host", b"127.0.0.1:8000"), (b"origin", b"http://localhost:1420"),
                          (b"x-agent-local", b"1")])
    for patch in ({"client": ("10.1.2.3", 443)}, {"headers": scope["headers"][1:]},
                  {"headers": [scope["headers"][0], scope["headers"][2]]}):
        with pytest.raises(HTTPException) as caught:
            device_directory(Request({**scope, **patch}), "codex")
        assert caught.value.status_code == 403
    assert not (tmp_path / ".jyje").exists()
    directory = device_directory(Request(scope), "codex")
    path = directory / "auth.json"
    write_private(path, b"one")
    write_private(path, b"two")
    assert path.read_bytes() == b"two"
    if os.name == "posix":
        assert directory.stat().st_mode & 0o777 == 0o700
        assert path.stat().st_mode & 0o777 == 0o600


def test_inference_is_child_of_review(monkeypatch):
    monkeypatch.delenv("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", raising=False)

    async def verify():
        headers = {"x-agent-provider": "fake"}
        async with app.router.lifespan_context(app), client() as api:
            response = await api.post("/runs", headers=headers, json={
                "kind": "chat", "prompt": "Plan and run an AI review: Ask the owner.",
            })
            path = "/runs/" + response.json()["id"]
            async with asyncio.timeout(15):
                while (await api.get(path)).json()["status"] == "running":
                    await asyncio.sleep(.02)
                (await api.post(path + "/resume", headers=headers, json={"approved": True})).raise_for_status()
                await api.get(path + "/events")
            data = (await api.get(path + "/observability")).json()
            spans = data["spans"]
            review = next(s for s in spans if s["name"] == "task.llm_review")
            approval = next(s for s in spans if s["name"] == "agent.approval")
            assert review["parent"] == approval["id"]
            generation = next(s for s in spans if s["parent"] == review["id"])
            assert generation["inference"]["provider"] == "fake"
            assert generation["inference"]["model"] == "FakeLLM"
            assert "Ask the owner" not in str(data)

    asyncio.run(verify())


@pytest.mark.skipif(os.name == "nt", reason="The CLI offers plaintext storage only on a POSIX terminal")
@pytest.mark.parametrize("together", [False, True], ids=["prompt-after-code", "prompt-with-code"])
def test_copilot_login_accepts_private_plaintext_storage(tmp_path, monkeypatch, together):
    # The CLI skips its plaintext prompt without a terminal and then discards the token.
    # The prompt can also arrive in the same read as the device code.
    code = "To authenticate, visit https://github.com/login/device and enter code ABCD-1234."
    ask = "System keychain unavailable. Store token in plaintext config file? (y/N) "
    terminal = (
        "if not (sys.stdin.isatty() and sys.stdout.isatty()):\n"
        "    print('Login succeeded, but the token was not saved.', file=sys.stderr); sys.exit(1)\n"
    )
    if together:
        script = (
            terminal
            + f"sys.stdout.write({code!r} + '\\nWaiting for authorization...\\n' + {ask!r}); sys.stdout.flush()\n"
            "answer = sys.stdin.readline()\n"
        )
    else:
        script = (
            f"print({code!r}, flush=True)\n"
            "print('Waiting for authorization...', flush=True)\n"
            + terminal
            + f"answer = input({ask!r})\n"
        )
    cli = tmp_path / "copilot"
    cli.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        + script
        + "if answer.strip().lower() != 'y': sys.exit(1)\n"
        "open(os.path.join(os.environ['COPILOT_HOME'], 'config.json'), 'w').write('{}')\n"
        "print('Signed in successfully.', flush=True)\n"
    )
    cli.chmod(0o700)
    monkeypatch.setenv("COPILOT_CLI_PATH", str(cli))
    from apps.api.fastapi.device_models import Copilot

    async def run():
        account = Copilot()
        try:
            assert await account.login() == ("https://github.com/login/device", "ABCD-1234")
            await asyncio.wait_for(account.authorize(), 10)
            assert os.path.isfile(os.path.join(account.env["COPILOT_HOME"], "config.json"))
            assert account.login_terminal is None
        finally:
            await account.close()

    asyncio.run(run())


def test_reasoning_effort_follows_the_model_profile():
    async def verify():
        async with client() as api:
            levels = (await api.get("/providers/openai/efforts", params={"model": "gpt-5-mini"})).json()["levels"]
            assert {"low", "medium", "high"} <= set(levels)
            assert (await api.get("/providers/openai/efforts", params={"model": "gpt-4o"})).json() == {"levels": []}
            assert (await api.get("/providers/codex/efforts", params={"model": "gpt-5"})).json() == {"levels": []}
            claude = (await api.get("/providers/anthropic/efforts", params={"model": "claude-opus-4-5-20251101"})).json()
            assert claude["levels"][:3] == ["low", "medium", "high"]

            def request(provider, key, name, effort=""):
                headers = {"x-agent-provider": provider, "x-agent-key": key, "x-agent-model": name}
                if effort:
                    headers["x-agent-effort"] = effort
                return httpx.Request("POST", "http://test/runs", headers=headers)

            openai = models.selected_model(request("openai", "sk-local-effort", "gpt-5-mini", "high"), False)
            assert openai.reasoning_effort == "high"
            # Without a choice, the default model keeps its fast setting.
            assert models.selected_model(request("openai", "sk-local-effort", "gpt-5-mini"), False).reasoning_effort == "minimal"
            anthropic = models.selected_model(
                request("anthropic", "sk-ant-local-effort", "claude-opus-4-5-20251101", "low"), False
            )
            assert anthropic.reasoning_effort == "low"
            with pytest.raises(models.HTTPException) as error:
                models.selected_model(request("openai", "sk-local-effort", "gpt-4o", "high"), False)
            assert error.value.status_code == 422

    asyncio.run(verify())
