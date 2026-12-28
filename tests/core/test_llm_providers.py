import os
import unittest
from unittest.mock import patch

from agent_workbench_core import (
    FakeLLM,
    FakeRule,
    ProviderConfigurationError,
    ProviderSpec,
    build_chat_model,
    make_chat_model,
)
from agent_workbench_core.runtime import count_words
from examples.fake_llm import deepagents_example, langchain_example, langgraph_example


class FakeLLMTests(unittest.IsolatedAsyncioTestCase):
    async def test_stream_and_invoke_agree(self):
        model = FakeLLM(rules=(FakeRule(r"^hello (.+)$", "Hi, {1}!"),), chunk_size=3)
        self.assertEqual(model.invoke("Hello Ada").text, "Hi, Ada!")
        self.assertEqual((await model.ainvoke("Hello Ada")).text, "Hi, Ada!")
        self.assertEqual("".join(chunk.text for chunk in model.stream("Hello Ada")), "Hi, Ada!")
        self.assertEqual("".join([chunk.text async for chunk in model.astream("Hello Ada")]), "Hi, Ada!")
        self.assertEqual(model.invoke("Hello Ada", stop=[","]).text, "Hi")

    async def test_tool_calls_match_with_json_escaping(self):
        model = FakeLLM().bind_tools([count_words])
        prompt = 'Count words in "quoted" words'
        expected = model.invoke(prompt).tool_calls
        chunks = [chunk async for chunk in model.astream(prompt)]
        self.assertEqual(chunks[0].tool_calls, expected)
        self.assertEqual(expected[0]["args"], {"text": '"quoted" words'})
        self.assertEqual(FakeLLM().invoke(prompt).tool_calls, [])

    def test_framework_examples(self):
        for scenario, expected in [
            (langchain_example, "Hello, Ada!"),
            (langgraph_example, "Category: support"),
            (deepagents_example, "Word count: 3."),
        ]:
            for stream in [False, True]:
                with self.subTest(scenario=scenario.__name__, stream=stream):
                    self.assertEqual("".join(scenario(stream)), expected)


class ProviderTests(unittest.TestCase):
    def test_adapter_construction_offline(self):
        env = {
            "OPENAI_API_KEY": "test",
            "OPENROUTER_API_KEY": "test",
            "NVIDIA_API_KEY": "test",
            "NVIDIA_BASE_URL": "http://localhost:8001/v1",
            "LITELLM_API_KEY": "test",
            "LITELLM_BASE_URL": "http://localhost:4000",
        }
        adapters = {
            "fake": "FakeLLM", "openai": "ChatOpenAI", "nim": "ChatNVIDIA",
            "openrouter": "ChatOpenRouter", "litellm": "ChatOpenAI",
        }
        with patch.dict(os.environ, env, clear=True):
            for provider, adapter in adapters.items():
                with self.subTest(provider=provider):
                    self.assertEqual(type(make_chat_model(provider=provider, model="fixture")).__name__, adapter)

    def test_litellm_reports_token_usage(self):
        env = {"LITELLM_API_KEY": "test", "LITELLM_BASE_URL": "http://localhost:4000"}
        with patch.dict(os.environ, env, clear=True):
            self.assertTrue(make_chat_model(provider="litellm", model="fixture").stream_usage)

            def usage(kind, base_url):
                spec = ProviderSpec(id=kind, type=kind, name=kind, base_url=base_url, api_key="test")
                return build_chat_model(spec, "fixture").stream_usage

            self.assertTrue(usage("litellm", "http://localhost:4000"))
            self.assertTrue(usage("openai", "https://api.openai.com/v1"))
            # Other servers may reject the option, so LangChain's default stays.
            self.assertFalse(usage("openai", "http://localhost:9000/v1"))
            self.assertFalse(usage("openai-compatible", "http://localhost:9000/v1"))

    def test_missing_provider_settings(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ProviderConfigurationError, "OPENAI_API_KEY"):
                make_chat_model()
            with self.assertRaisesRegex(ProviderConfigurationError, "LLM_MODEL"):
                make_chat_model(provider="openrouter")
            with self.assertRaisesRegex(ProviderConfigurationError, "LLM_PROVIDER"):
                make_chat_model(provider="unknown")

    def test_codex_uses_subscription_adapter(self):
        with patch("langchain_openai.chatgpt_oauth.DEFAULT_STORE_PATH") as store:
            store.is_file.return_value = True
            with patch("langchain_openai.chat_models.codex._ChatOpenAICodex") as adapter:
                make_chat_model(provider="codex", model="fixture")
                adapter.assert_called_once()
                self.assertEqual(adapter.call_args.kwargs["model"], "fixture")
                with patch.dict(os.environ, {}, clear=True):
                    make_chat_model(provider="codex")
                self.assertEqual(adapter.call_args.kwargs["model"], "gpt-5.6-luna")

    def test_openai_compatible_protocols(self):
        with patch.dict(os.environ, {"LLM_BASE_URL": "https://gateway.example/v1", "LLM_API_KEY": "test"}, clear=True):
            model = make_chat_model(provider="openai-compatible", model="route")
            self.assertFalse(model.use_responses_api)
            self.assertEqual(str(model.root_client.base_url), "https://gateway.example/v1/")
            with patch.dict(os.environ, {"LLM_OPENAI_API": "responses"}):
                self.assertTrue(make_chat_model(provider="openai-compatible", model="route").use_responses_api)
            with patch.dict(os.environ, {"LLM_OPENAI_API": "unknown"}):
                with self.assertRaisesRegex(ProviderConfigurationError, "LLM_OPENAI_API"):
                    make_chat_model(provider="openai-compatible", model="route")

    def test_anthropic_compatible_url_and_auth(self):
        import httpx2 as httpx

        def respond(client, request, **options):
            self.assertEqual(str(request.url), "https://gateway.example/proxy/v1/messages")
            self.assertEqual(request.headers["authorization"], "Bearer test")
            return httpx.Response(200, request=request, json={
                "id": "msg_fixture",
                "type": "message",
                "role": "assistant",
                "model": "route",
                "content": [{"type": "text", "text": "Hello"}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            })

        env = {"LLM_BASE_URL": "https://gateway.example/proxy/v1/", "LLM_AUTH_TOKEN": "test"}
        with patch.dict(os.environ, env, clear=True), patch.object(httpx.Client, "send", autospec=True, side_effect=respond):
            self.assertEqual(make_chat_model(provider="anthropic-compatible", model="route").invoke("Hi").text, "Hello")

    def test_compatible_transports_forward_current_trace_context(self):
        from opentelemetry import trace

        env = {"LLM_BASE_URL": "https://gateway.example/v1", "LLM_API_KEY": "test",
               "AGENT_FORWARD_TRACE_CONTEXT": "1"}
        context = trace.SpanContext(trace_id=1, span_id=2, is_remote=False,
                                    trace_flags=trace.TraceFlags(1))
        with patch.dict(os.environ, env, clear=True):
            for name in ("openai-compatible", "anthropic-compatible"):
                with self.subTest(provider=name):
                    model = make_chat_model(provider=name, model="route")
                    with model.http_client as client:
                        request = client.build_request("POST", env["LLM_BASE_URL"])
                        with trace.use_span(trace.NonRecordingSpan(context)):
                            client.event_hooks["request"][0](request)
                        self.assertEqual(
                            request.headers["traceparent"],
                            "00-00000000000000000000000000000001-0000000000000002-01",
                        )
