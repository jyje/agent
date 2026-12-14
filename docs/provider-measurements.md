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

## Local LiteLLM Proxy

A real LiteLLM Proxy 1.113.2 ran over loopback with a deterministic HTTP fixture as its upstream. All listed requests returned HTTP 200. Tool-call tests decoded the returned arguments and executed the local word-count tool. No external inference was involved.

| Route | Invoke total | First streamed text | Stream total | Tool-call total |
| --- | ---: | ---: | ---: | ---: |
| OpenAI Chat Completions | 260.1 ms | 232.1 ms | 234.8 ms | 12.4 ms |
| OpenAI Responses | 243.8 ms | 40.2 ms | 41.4 ms | 11.3 ms |
| Anthropic Messages | 310.3 ms | 15.2 ms | 15.8 ms | 12.6 ms |

The three adapters also passed the same checks directly against the fixture. NVIDIA NIM, OpenRouter, and metered OpenAI API were not exercised live because their credentials were unavailable in the test environment.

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
