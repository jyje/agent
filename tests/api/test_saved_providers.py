"""Exercise persistent saved API providers (OpenAI, Anthropic, Gemini)."""

import asyncio
import json

import httpx

from apps.api.fastapi import provider_store, session_model as models
from apps.api.fastapi.main import app


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def test_saved_providers_crud_uniqueness_and_discovery(monkeypatch, tmp_path):
    monkeypatch.setenv("AGENT_STATE_PATH", str(tmp_path / "state.sqlite3"))

    real_get = httpx.AsyncClient.get

    async def fake_get(self, url, *args, headers=None, params=None, **kwargs):
        text_url = str(url)
        if not text_url.startswith("https://"):
            return await real_get(self, url, *args, headers=headers, params=params, **kwargs)
        if text_url.startswith("https://api.openai.com/v1"):
            assert headers == {"Authorization": "Bearer sk-openai-test"}
            data = [{"id": "gpt-5-mini"}, {"id": "text-embedding-3-small"}]
        elif text_url.startswith("https://api.anthropic.com/v1"):
            assert headers == {
                "x-api-key": "sk-ant-test",
                "anthropic-version": models.ANTHROPIC_VERSION,
            }
            data = [{"id": "claude-sonnet-4-5", "display_name": "Claude Sonnet 4.5"}]
        elif text_url.startswith("https://generativelanguage.googleapis.com/v1beta/openai"):
            assert headers == {"Authorization": "Bearer AIza-gemini-test"}
            data = [
                {"id": "models/gemini-2.5-flash", "display_name": "Gemini 2.5 Flash"},
                {"id": "models/text-embedding-004"},
            ]
        else:
            raise AssertionError(f"Unexpected URL: {text_url}")
        return httpx.Response(200, request=httpx.Request("GET", text_url), json={"data": data})

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    async def verify():
        async with client() as api:
            assert (await api.get("/providers/saved")).json() == []

            openai = (
                await api.post(
                    "/providers/saved",
                    json={"type": "openai", "name": "Work OpenAI", "api_key": "sk-openai-test"},
                )
            )
            assert openai.status_code == 200
            openai_body = openai.json()
            assert openai_body["id"].startswith("prov_")
            assert openai_body["name"] == "Work OpenAI"
            assert openai_body["has_key"] is True
            assert "api_key" not in openai_body

            # Duplicate name (case-insensitive) is rejected.
            dup = await api.post(
                "/providers/saved",
                json={"type": "anthropic", "name": "  work openai  ", "api_key": "sk-ant-test"},
            )
            assert dup.status_code == 409

            # Reserved built-in provider name is rejected.
            reserved = await api.post(
                "/providers/saved",
                json={"type": "gemini", "name": "GitHub Copilot", "api_key": "AIza-gemini-test"},
            )
            assert reserved.status_code == 409

            anthropic = (
                await api.post(
                    "/providers/saved",
                    json={"type": "anthropic", "name": "Claude Main", "api_key": "sk-ant-test"},
                )
            )
            assert anthropic.status_code == 200
            anthropic_id = anthropic.json()["id"]

            gemini = (
                await api.post(
                    "/providers/saved",
                    json={"type": "gemini", "name": "Gemini Main", "api_key": "AIza-gemini-test"},
                )
            )
            assert gemini.status_code == 200
            gemini_id = gemini.json()["id"]

            # Persisted in app folder as providers.json.
            saved_path = provider_store.providers_file()
            assert saved_path == tmp_path / "providers.json"
            raw = json.loads(saved_path.read_text(encoding="utf-8"))
            assert len(raw) == 3

            # Discover models using saved keys without sending X-Agent-Key.
            o_models = (await api.post(f"/providers/saved/{openai_body['id']}/models")).json()
            assert o_models == {"gpt-5-mini": "gpt-5-mini"}

            a_models = (await api.post(f"/providers/saved/{anthropic_id}/models")).json()
            assert a_models == {"claude-sonnet-4-5": "Claude Sonnet 4.5"}

            g_models = (await api.post(f"/providers/saved/{gemini_id}/models")).json()
            assert g_models == {"gemini-2.5-flash": "Gemini 2.5 Flash"}

            # Rename saved provider and verify duplicate rename is blocked.
            dup_rename = await api.patch(
                f"/providers/saved/{gemini_id}", json={"name": "work openai"}
            )
            assert dup_rename.status_code == 409

            renamed = await api.patch(
                f"/providers/saved/{gemini_id}", json={"name": "Gemini Personal"}
            )
            assert renamed.status_code == 200
            assert renamed.json()["name"] == "Gemini Personal"

            # selected_model resolves saved Gemini provider without X-Agent-Key header.
            req = httpx.Request(
                "POST",
                "http://test/runs",
                headers={"x-agent-provider": gemini_id, "x-agent-model": "gemini-2.5-flash"},
            )
            chat_model = models.selected_model(req, False)
            assert models.model_label(chat_model) == "gemini-2.5-flash"
            assert chat_model.openai_api_base == models.BASE["gemini"]

            # Discovery settings go to the database, so the file keeps its initial values.
            before = saved_path.read_text(encoding="utf-8")
            manual = await api.patch(
                f"/providers/saved/{gemini_id}",
                json={"discovery_enabled": False, "models": ["gemini-mine", "tuned/image-chat"]},
            )
            assert manual.json()["discovery_enabled"] is False
            assert manual.json()["customized"] is True
            assert json.loads(saved_path.read_text(encoding="utf-8")) == json.loads(before)
            assert (await api.post(f"/providers/saved/{gemini_id}/models")).json() == {
                "gemini-mine": "gemini-mine", "tuned/image-chat": "tuned/image-chat"}
            tuned = httpx.Request("POST", "http://test/runs", headers={
                "x-agent-provider": gemini_id, "x-agent-model": "tuned/image-chat"})
            assert models.model_label(models.selected_model(tuned, False)) == "tuned/image-chat"
            reset = await api.patch(
                f"/providers/saved/{gemini_id}", json={"discovery_enabled": None, "models": None}
            )
            assert (reset.json()["discovery_enabled"], reset.json()["models"]) == (True, [])
            assert reset.json()["customized"] is False

            # Delete provider.
            deleted = await api.delete(f"/providers/saved/{anthropic_id}")
            assert deleted.status_code == 200
            remaining = (await api.get("/providers/saved")).json()
            assert [item["name"] for item in remaining] == ["Work OpenAI", "Gemini Personal"]

    asyncio.run(verify())
