# Provider smoke measurements

Measured on 2026-12-12. Each number is one wall-clock observation. First text measures visible text, which can arrive after tool calls or non-text events. These measurements verify functional paths. They are unsuitable for ranking provider performance.

## Live Codex subscription

The original default, `gpt-5.5`, returned HTTP 400 with `model_not_in_accessible_catalog`. This account's model catalog returned HTTP 200 and included `gpt-5.6-luna`. After the test passed, the template default was updated to `gpt-5.6-luna`. Model availability depends on the account.

| Path | Result | First text | Total |
| --- | --- | ---: | ---: |
| SDK invoke | Returned `READY` | | 1,234 ms |
| SDK stream | Returned `READY` in one text chunk | 1,181 ms | 1,274 ms |
| SDK tool call | Called `count_words`, executed locally, returned 3 | | 1,143 ms |
| FastAPI → Deep Agents → Codex | Tool ran, final response was 3, four SSE snapshots observed | 2,685 ms | 2,781 ms |

### Saved device login, full workflow

Measured on 2026-12-19 with the login saved by Settings, after an API restart. `gpt-6-luna` ran through FastAPI and Deep Agents.

| Step | First text | Total |
| --- | ---: | ---: |
| Chat that calls `count_words` | 5.0 s | 5.1 s |
| Follow-up in the same session | 2.6 s | 2.7 s |
| AI review plan until it waits for approval | 13.7 s | 13.8 s |
| Approved workflow, all four tasks | | 2.4 s |

Model spans recorded the provider, model and token counts. In a separate run the model counted the words itself and skipped the tool once, so the check names the tool in its prompt.

## GitHub Copilot device login

Measured on 2026-12-19 with the saved device login, SDK 1.0.35 and the runtime that the SDK downloads (1.0.112). The account listed 15 models. Both models passed every step. The Haiku column shows the range of three concurrent runs.

| Step, total time | `gpt-6-luna` | `claude-haiku-5.5` |
| --- | ---: | ---: |
| Chat that calls `count_words` | 11.6 s | 8.0 to 8.6 s |
| Follow-up in the same session | 3.6 s | 3.5 to 3.6 s |
| AI review plan until it waits for approval | 15.3 s | 12.6 to 16.1 s |
| Approved workflow, all four tasks | 4.3 s | 3.8 to 7.7 s |

The runtime must match the SDK. CLI 1.0.69 returned a reply that the SDK never matched to the request, and CLI 1.0.129 uses protocol 4 while the SDK accepts only 3. The API therefore prefers the downloaded runtime, and Settings reports a mismatch. That runtime has no login command, so a new sign-in still uses the Copilot CLI.

`claude-haiku-5.5` sometimes returned blank text or blank tool arguments. The adapter asks once more and counts the tokens of both calls.

```sh
uv run python -m scripts.check_device_login codex --model gpt-6-luna
uv run python -m scripts.check_device_login copilot --model gpt-6-luna
```

Omit `--model` to list the models without inference.

## Local LiteLLM Proxy

A real LiteLLM Proxy 1.113.2 ran over loopback with a deterministic HTTP fixture as its upstream. All listed requests returned HTTP 200. Tool-call tests decoded the returned arguments and executed the local word-count tool. No external inference was involved.

| Route | Invoke total | First streamed text | Stream total | Tool-call total |
| --- | ---: | ---: | ---: | ---: |
| OpenAI Chat Completions | 260.1 ms | 232.1 ms | 234.8 ms | 12.4 ms |
| OpenAI Responses | 243.8 ms | 40.2 ms | 41.4 ms | 11.3 ms |
| Anthropic Messages | 310.3 ms | 15.2 ms | 15.8 ms | 12.6 ms |

The three adapters also passed the same checks directly against the fixture. Direct NVIDIA NIM, OpenRouter, and metered OpenAI API adapters were not exercised live because their direct credentials were unavailable in the test environment.

### Live in-cluster LiteLLM Proxy to NVIDIA NIM

Measured on 2026-12-30 from a live `agent-aegra` pod on `r4spi` using `provider=litellm` against the in-cluster LiteLLM Proxy (`v1.110.4`) forwarding to `nvidia/nemotron-3.5-lightning-30b-a3b` with reasoning enabled.

| Path | Result | First text | Total |
| --- | --- | ---: | ---: |
| SDK invoke | Returned `READY` (22 in / 145 out, 141 reasoning) | | 2,833 ms |
| SDK stream | Returned `READY` with streamed usage (12 in / 129 out, 128 reasoning) | 2,408 ms | 2,554 ms |
| SDK tool call | Called `count_words`, executed locally, returned `4` | | 2,512 ms |

## Local Langfuse AI Gateway and OTel

Measured on 2026-12-12 with Langfuse Web 4.97.0 and the official Rust Gateway in Compose. Each row gives the range of two cold FastAPI tool round trips against a deterministic upstream that streams native API events. No metered model was used. First text is measured from sending `POST /runs` to reading the first nonempty FastAPI SSE output, and total ends when its SSE response closes.

| Gateway route | First text | Total | SSE snapshots | Gateway observations |
| --- | ---: | ---: | ---: | ---: |
| OpenAI Chat Completions | 623-652 ms | 658-690 ms | 4 | 2 |
| OpenAI Responses | 663-687 ms | 691-714 ms | 4 | 2 |
| Anthropic Messages | 983-1,137 ms | 1,022-1,175 ms | 4 | 2 |

All three executed `count_words` for the phrase `one two three` and streamed the final result `3`. The Langfuse Observations v2 API confirmed the chain `POST /runs → agent.run → two Gateway generations` for each trace using the stored trace and parent observation IDs. Both model observations in each trace carried fixture usage of 10 input tokens and 2 output tokens.

The eight-container local project included Web, Worker, Rust Gateway, PostgreSQL, ClickHouse, Redis, object storage, and the fixture. A post-start Docker stats sample reported about 1.91 GiB across those containers, including 5.4 MiB for the Gateway. Host and VM overhead is outside that sample. [Official Compose guide](https://langfuse.com/self-hosting/deployment/docker-compose)

### Repository Compose reproduction

The pinned lab ran on a second local Compose project, using the checked-in HTTP fixture. The three chat traces each contained `POST /runs → agent.run`, with one `tool.count_words` observation of type TOOL and two Gateway generations as children of the run.

| Gateway route | First FastAPI SSE text | SSE complete |
| --- | ---: | ---: |
| OpenAI Chat Completions | 515 ms | 552 ms |
| OpenAI Responses | 685 ms | 710 ms |
| Anthropic Messages | 978 ms | 1,017 ms |

A separate pipeline trace contained `POST /runs → agent.run → agent.approval`. Approval arrived in a new HTTP request without the original trace header. Langfuse stored the `agent.approval.approved=true` attribute on the child span, and the pipeline returned `one two`. This workflow made zero model requests. [Run the Compose lab](gateway-langfuse.md#isolated-compose-lab)
