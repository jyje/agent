# LLM 공급자

[English](providers.md) / [한국어](providers-ko.md) / [홈](../README-ko.md)

Python SDK는 `make_chat_model(provider=..., model=...)`을 제공하고, FastAPI의 Deep Agents 대화도 같은 팩토리를 사용합니다. API 또는 사이드카 프로세스 환경에 `LLM_PROVIDER`와 `LLM_MODEL`을 설정합니다. Python 인자를 전달하면 해당 환경 변수보다 우선합니다. 기존 `AGENT_MODEL=openai:gpt-4.1-mini` 형식도 지원합니다. 공급자를 바꾼 뒤 프로세스를 재시작합니다.

| `LLM_PROVIDER` | 설정 |
| --- | --- |
| `fake` | 자격 증명과 네트워크 연결이 필요 없습니다. 마지막 메시지에 처음 매칭되는 정규식 규칙으로 텍스트 또는 도구 호출을 반환합니다. |
| `nim` | 호스팅 NIM은 `NVIDIA_API_KEY`를 사용합니다. 자체 NIM은 `NVIDIA_BASE_URL`에 `http://localhost:8001/v1` 같은 주소를 설정합니다. 선택적으로 `LLM_ENABLE_THINKING=true` 또는 `false`를 NIM의 채팅 템플릿에 전달할 수 있습니다. |
| `codex` | 실험적인 LangChain Codex OAuth 어댑터로 ChatGPT 구독을 사용합니다. 에이전트와 같은 OS 계정에서 `uv run python -m agent_workbench_core.codex_login`으로 로그인합니다. 기기 코드 방식은 `--device`를 붙입니다. 기본값은 `gpt-5.6-luna`이며, 필요한 경우 계정에서 사용할 수 있는 모델을 `LLM_MODEL`로 설정합니다. 토큰 저장 경로는 `~/.langchain/chatgpt-auth.json`입니다. Python의 `invoke()`가 응답 하나를 반환할 때도 Codex의 HTTP 전송은 스트리밍입니다. |
| `openai-compatible` | `LLM_BASE_URL`(보통 `/v1`로 끝나는 주소), `LLM_API_KEY`, `LLM_MODEL`을 설정합니다. 기본은 Chat Completions이며 `LLM_OPENAI_API=responses`로 Responses를 선택할 수 있습니다. |
| `anthropic-compatible` | `LLM_BASE_URL`과 `LLM_MODEL`을 설정합니다. `x-api-key` 방식은 `LLM_API_KEY`, Bearer 방식은 `LLM_AUTH_TOKEN`을 사용합니다. Anthropic Messages를 호출합니다. |
| `litellm` | 기존 LiteLLM Proxy 설정입니다. `LITELLM_BASE_URL`, `LITELLM_API_KEY`, `LLM_MODEL`로 OpenAI 경로를 사용합니다. |
| `openrouter` | `OPENROUTER_API_KEY`와 OpenRouter 모델 ID인 `LLM_MODEL`을 설정합니다. |
| `openai` | OpenAI API입니다. `OPENAI_API_KEY`를 설정합니다. 기본 모델은 `gpt-4.1-mini`입니다. |

LiteLLM에는 두 공용 어댑터를 모두 사용할 수 있습니다. 게이트웨이와 모델에 맞춰 프로토콜을 선택합니다. 도구 호출과 스트리밍은 선택한 경로에서 지원해야 합니다. [LiteLLM API 엔드포인트](https://docs.litellm.ai/docs/supported_endpoints)

`LLM_TIMEOUT` 기본값은 180초입니다. 에이전트 도구를 사용하려면 도구 호출을 지원하는 모델과 엔드포인트를 선택합니다. NVIDIA NIM과 Codex 설정은 [Python AI 템플릿](https://github.com/jyje/template-pilot-ai-python/tree/main/src/pilot_kit)을 참고했습니다. [LangChain 공급자 문서](https://docs.langchain.com/oss/langchain/models) · [Codex 어댑터](https://reference.langchain.com/python/langchain-openai/chat_models/codex)

[Langfuse Rust Gateway 연결 설정과 검증 시나리오](gateway-langfuse-ko.md)

## FakeLLM 예제

```sh
uv run python -m examples.fake_llm langchain
uv run python -m examples.fake_llm langgraph --stream
uv run python -m examples.fake_llm deepagents --stream
uv run python -m pytest
```

세 예제 모두 `--stream` 유무에 따라 스트리밍과 일반 호출을 실행합니다. `FakeLLM`의 `invoke()`, `ainvoke()`, `stream()`, `astream()`은 같은 규칙을 사용합니다. 사용자 입력과 도구 결과를 각각 매칭할 수 있으며, 도구 호출은 도구가 바인딩된 경우에만 생성합니다. 단건 테스트는 `FakeLLM(rules=...)`에 `FakeRule`을 전달해 정의합니다.

```sh
LLM_PROVIDER=fake uv run uvicorn apps.api.fastapi.main:app --host 127.0.0.1 --port 8000
```

Chat에서 `Count words in one two three`를 입력하면 외부 모델 없이 실제 도구 실행과 SSE 결과를 확인할 수 있습니다.

## A2UI 예제

```sh
uv run python -m examples.a2ui_form
uv run python -m examples.a2ui_form --wire
```

오프라인 에이전트가 [A2UI](https://a2ui.org/specification/v1.0-a2ui/) v1.0 메시지로 입력 폼을 보여 주고 사용자의 액션에 응답합니다. `render_surface` 도구는 `a2ui-core`로 컴포넌트를 기본 카탈로그에 맞춰 검사하고, 잘못된 서피스는 보내지 않고 오류를 모델에 돌려줍니다. 화면이 없는 렌더러가 메시지를 적용하고, 입력한 이름과 버튼 클릭을 받아 바인딩을 풀어 액션으로 돌려보냅니다. `--wire`를 붙이면 메시지를 JSON 줄로 출력합니다.
