"""Deterministic LangChain chat model for examples and offline tests."""

import asyncio
import json
import re
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass
from typing import Any, Literal

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import PositiveInt


@dataclass(frozen=True)
class FakeRule:
    """Match the latest message by role and regular expression, in declaration order."""

    pattern: str
    reply: str = ""
    role: Literal["human", "tool"] = "human"
    tool: str | None = None
    arguments: str = "{}"


WORKFLOW_PROMPT = r"^Plan and run (?:a text|an AI) review:\s*(.+)$"
WORKFLOW_TITLES = ["Normalize text", "Count words", "Format uppercase", "Collect results"]

# A flat A2UI v1.0 component list that a model could write. Text and inputs read the data model
# through {"@path": ...}, and the button sends an action event with its context resolved.
WELCOME_FORM = [
    {"id": "root", "component": "Card", "child": "layout"},
    {"id": "layout", "component": "Column", "children": ["title", "name_field", "submit", "greeting"]},
    {"id": "title", "component": "Text", "text": "Welcome to the team"},
    {"id": "name_field", "component": "TextField", "label": "Your name", "value": {"@path": "/teammate/name"}},
    {"id": "submit_label", "component": "Text", "text": "Say hello"},
    {"id": "submit", "component": "Button", "child": "submit_label", "variant": "primary",
     "action": {"event": {"name": "submit", "context": {"name": {"@path": "/teammate/name"}}}}},
    {"id": "greeting", "component": "Text", "text": {"@path": "/greeting"}},
]

# The catalog has no Chart, so a strict check rejects this surface before anything is shown.
CHART_SURFACE = [{"id": "root", "component": "Chart", "title": "First week"}]

A2UI_RULES = (
    FakeRule(r"^Ask the new teammate for their name\.$", tool="render_surface", arguments=json.dumps({
        "surface_id": "welcome",
        "components": WELCOME_FORM,
        "data": {"teammate": {"name": ""}, "greeting": ""},
    })),
    FakeRule(r'^A2UI action submit on surface (\w+): \{\s*"name":\s*"(.+?)"\s*\}$',
             tool="update_surface_data", arguments=json.dumps({
                 "surface_id": "{1}",
                 "values": {"/teammate/name": "{2}", "/greeting": "Welcome aboard, {2}!"},
             })),
    FakeRule(r"^Show a chart of Ada's first week\.$", tool="render_surface", arguments=json.dumps({
        "surface_id": "week", "components": CHART_SURFACE,
    })),
    FakeRule(r'^\[(?:\{"version": "1\.0", "deleteSurface": \{[^}]*\}\}, )?'
             r'\{"version": "1\.0", "createSurface": \{"surfaceId": "(\w+)"',
             "The {1} surface is on screen. I am waiting for the user.", role="tool"),
    FakeRule(r'^\[\{"version": "1\.0", "updateDataModel": \{"surfaceId": "(\w+)"',
             "I updated the {1} surface.", role="tool"),
    FakeRule(r"^Invalid A2UI, nothing was shown: Surface not found",
             "That surface is not on screen, so I changed nothing.", role="tool"),
    FakeRule(r"^Invalid A2UI, nothing was shown",
             "The catalog has no such component, so I showed nothing. I can use the components it offers.", role="tool"),
)

# Fixed replies for the Gallery Tests tab. packages/api-client/gallery-tests.ts checks how each one is drawn.
RENDER_REPLIES = {
    "short reply": "Hello! How can I help?",
    "table": """Here is the plan for **"Bind the web server"**:

| Stage | Goal | What to do | Where it runs |
|-------|------|------------|---------------|
| 1️⃣ **Normalize** | Bring the text into a consistent format. | • Trim whitespace.<br>• Use the `count_words` tool. | On the server, before review |
| 2️⃣ **Count** | Verify the word count. | • Adjust the wording. | On the server, after review |

The table is complete.""",
    "lists and code": """**How the plan maps**

1. **Create four pending todos** (indices 0-3).
2. **Set dependencies**:
   - Todo 1 depends on todo 0.

- [x] done
- [ ] todo

```python
def greet(name: str) -> str:
    # Return a greeting.
    return f"hello {name}"
```

See [the docs](https://example.com/docs) at 10:30 :smile:.""",
    "images and video": """An image in Markdown:

![Project mark](https://raw.githubusercontent.com/jyje/agent/main/packages/design-tokens/jyje.png)

An image in HTML:

<img src="https://raw.githubusercontent.com/jyje/agent/main/packages/design-tokens/jyje.png" alt="Small mark" width="56">

A video in Markdown:

![Big Buck Bunny](https://www.youtube.com/watch?v=aqz-KE-bpKQ)

A video in HTML:

<iframe src="https://www.youtube.com/embed/aqz-KE-bpKQ" title="Big Buck Bunny" width="560" height="315"></iframe>

A link stays a link: [watch on YouTube](https://www.youtube.com/watch?v=aqz-KE-bpKQ).""",
    "unsafe HTML": """Safe tags stay: <b style="position:fixed;top:0" onclick="window.__galleryUnsafe=1">bold</b>.

<script>window.__galleryUnsafe=2</script>

<img src="data:image/png;base64,broken" alt="broken" onerror="window.__galleryUnsafe=3"> <iframe src="about:blank"></iframe>

<iframe src="https://www.youtube.com.example.com/embed/aqz-KE-bpKQ"></iframe>

[link](javascript:window.__galleryUnsafe=4)

:iframe{src="about:blank"} and :script{src="data:text/javascript,window.__galleryUnsafe=5"} stay text.""",
}

RENDER_RULES = tuple(
    FakeRule(rf"^Rendering test: {name}$", reply) for name, reply in RENDER_REPLIES.items()
)

DEFAULT_RULES = (
    *A2UI_RULES,
    *RENDER_RULES,
    FakeRule(r"^Workflow brief: (.+?)\n", "{1}"),
    FakeRule(r"^Review for clarity: (.+)$", "Try a more direct instruction: “{1}” Add a clear owner and deadline."),
    FakeRule(r"^Plan and run an AI review:", tool="write_todos", arguments=json.dumps({
        "todos": [
            {"id": "normalize", "content": "Normalize text", "status": "pending", "depends_on": []},
            {"id": "count", "content": "Count words", "status": "pending", "depends_on": ["normalize"]},
            {"id": "review", "content": "AI review", "status": "pending", "depends_on": ["normalize"]},
            {"id": "collect", "content": "Collect results", "status": "pending", "depends_on": ["count", "review"]},
        ],
    })),
    FakeRule(WORKFLOW_PROMPT, tool="write_todos", arguments=json.dumps({
        "todos": [
            {"id": "normalize", "content": "Normalize text", "status": "pending", "depends_on": []},
            {"id": "count", "content": "Count words", "status": "pending", "depends_on": ["normalize"]},
            {"id": "uppercase", "content": "Format uppercase", "status": "pending", "depends_on": ["normalize"]},
            {"id": "collect", "content": "Collect results", "status": "pending", "depends_on": ["count", "uppercase"]},
        ],
    })),
    FakeRule(r"^remember this document title: (.+)$", "I’ll use the document title **{1}** in the next step."),
    FakeRule(r"^Review this draft excerpt and count its words: (.+)$",
             tool="count_words", arguments='{"text":"{1}"}'),
    FakeRule(r"^plan a documentation update[.!]?$", tool="write_todos", arguments=json.dumps({
        "todos": [
            {"id": "review", "content": "Review the current docs", "status": "in_progress", "depends_on": []},
            {"id": "draft", "content": "Draft updates", "status": "pending", "depends_on": ["review"]},
            {"id": "check", "content": "Check the changes", "status": "pending", "depends_on": ["draft"]},
        ],
    })),
    FakeRule(r"^Review the task dependencies for the deployment guide\.$",
             "The draft updates and link checks can run after the review. Final verification waits for both."),
    FakeRule(r"^Updated todo list", "I added the documentation tasks to the plan.", role="tool"),
    FakeRule(r"count(?: the)? words(?: in|:)?\s+(.+)", tool="count_words", arguments='{"text":"{1}"}'),
    FakeRule(r"^(\d+)$", "Word count: {1}.", role="tool"),
    FakeRule(r"^(hello|hi)[!.]?$", "Hello! This is a local FakeLLM response."),
)


class FakeLLM(BaseChatModel):
    rules: tuple[FakeRule, ...] = DEFAULT_RULES
    fallback: str = "FakeLLM received your message."
    chunk_size: PositiveInt = 8
    latency: float = 0
    tokens_per_second: PositiveInt = 200
    bound_tools: frozenset[str] = frozenset()

    @property
    def _llm_type(self) -> str:
        return "workbench-fake"

    def bind_tools(self, tools, **kwargs):
        definitions = [convert_to_openai_tool(tool) for tool in tools]
        names = frozenset(item["function"]["name"] for item in definitions if "function" in item)
        return self.model_copy(update={"bound_tools": names})

    @staticmethod
    def _expand(template: str, match: re.Match, *, json_value: bool = False) -> str:
        def replace(reference: re.Match) -> str:
            value = match[int(reference[1])] or ""
            return json.dumps(value)[1:-1] if json_value else value

        return re.sub(r"\{(\d+)\}", replace, template)

    def _reply(self, messages: list[BaseMessage], stop: list[str] | None) -> AIMessage:
        latest = messages[-1]
        reply = self.fallback
        if latest.type == "tool" and latest.name == "write_todos" and "propose_workflow" in self.bound_tools:
            prompt = next((message.text for message in reversed(messages) if message.type == "human"), "")
            if match := re.match(WORKFLOW_PROMPT, prompt, flags=re.IGNORECASE | re.DOTALL):
                return AIMessage(content="", tool_calls=[{
                    "id": f"fake-{len(messages)}-propose_workflow",
                    "name": "propose_workflow",
                    "args": {"steps": [
                        {"todo_index": 0, "handler": "normalize_text", "text": match[1]},
                        {"todo_index": 1, "handler": "count_words", "depends_on": [0]},
                        {"todo_index": 2, "handler": "llm_review" if prompt.lower().startswith("plan and run an ai") else "uppercase", "depends_on": [0]},
                        {"todo_index": 3, "handler": "collect", "depends_on": [1, 2]},
                    ]},
                }])
        if latest.type == "tool" and latest.name == "propose_workflow":
            return AIMessage(content="The text review plan is ready. Approve it to run the four tasks.")
        if latest.type == "human" and latest.text.startswith("Suggest an update plan based on the draft review"):
            review = next((message.text for message in reversed(messages[:-1])
                           if message.type == "tool" and message.text.isdigit()), "")
            if not review:
                return AIMessage(content="Please review the draft excerpt first.")
            return AIMessage(content=(
                f"The reviewed excerpt has {review} words. I suggest three steps:\n\n"
                "1. Review the deployment instructions.\n"
                "2. Draft clearer local and LAN setup steps.\n"
                "3. Verify the changes from a second device."
            ))
        title = next((message.text.partition(": ")[2] for message in reversed(messages[:-1])
                      if message.type == "human" and message.text.lower().startswith("remember this document title: ")), "")
        if latest.type == "human" and title and latest.text == "Think through what is left in the deployment guide and summarize it.":
            return AIMessage(
                content=(
                    f"Here is what is left for **{title}**:\n\n"
                    "- **Now**: finish the draft updates.\n"
                    "- **Next**: check the rollout links against the new draft.\n"
                    "- **Last**: check the changes from a second device."
                ),
                additional_kwargs={"reasoning_content": (
                    "1. The review is complete, and the draft updates are in progress.\n"
                    "2. The link check now depends on the draft, so it cannot start yet.\n"
                    "3. The final check waits for both of them."
                )},
            )
        if latest.type == "human" and latest.text in (
            "Create a to-do list for the document we discussed.",
            "Mark the first task in that list complete and start the second.",
        ) and "write_todos" in self.bound_tools:
            if not title:
                return AIMessage(content="Please provide a document title first.")
            if latest.text.startswith("Mark"):
                previous_plan = next((
                    call["args"]["todos"]
                    for message in reversed(messages[:-1]) if isinstance(message, AIMessage)
                    for call in message.tool_calls if call["name"] == "write_todos" and "todos" in call["args"]
                ), [])
                if len(previous_plan) < 2:
                    return AIMessage(content="Create the to-do list first.")
                todos = [
                    {**todo, "status": "completed" if index == 0 else "in_progress" if index == 1 else todo["status"]}
                    for index, todo in enumerate(previous_plan)
                ]
            else:
                todos = [
                    {"id": "review", "content": f"Review {title}", "status": "in_progress", "depends_on": []},
                    {"id": "draft", "content": f"Draft updates to {title}", "status": "pending", "depends_on": ["review"]},
                    {"id": "links", "content": "Check the rollout links", "status": "pending", "depends_on": ["review"]},
                    {"id": "verify", "content": "Check the changes", "status": "pending", "depends_on": ["draft", "links"]},
                ]
            return AIMessage(content="", tool_calls=[{
                "id": f"fake-{len(messages)}-write_todos", "name": "write_todos",
                "args": {"todos": todos},
            }])
        for rule in self.rules:
            if latest.type != rule.role or (rule.tool and rule.tool not in self.bound_tools):
                continue
            match = re.search(rule.pattern, latest.text, flags=re.IGNORECASE | re.DOTALL)
            if not match:
                continue
            reply = self._expand(rule.reply, match)
            if rule.tool:
                return AIMessage(content=reply, tool_calls=[{
                    "name": rule.tool,
                    "args": json.loads(self._expand(rule.arguments, match, json_value=True)),
                    "id": f"fake-{len(messages)}-{rule.tool}",
                }])
            break

        end = min((pos for word in stop or [] if (pos := reply.find(word)) >= 0), default=len(reply))
        if latest.type == "human" and any(token in latest.text.lower() for token in ("reason", "think", "생각", "추론")):
            reasoning = (
                "1. Parse the user's request and identify the key constraints.\n"
                "2. Compare candidate approaches and verify edge cases before answering.\n"
                "3. Synthesize a concise, actionable response."
            )
            answer = (
                "Here is the structured answer after reviewing the constraints:\n\n"
                "- **Streaming**: Emit reasoning and response tokens incrementally over SSE.\n"
                "- **Reasoning block**: Auto-open while thinking, then summarize elapsed seconds and collapse once the answer starts."
            )
            return AIMessage(
                content=answer,
                additional_kwargs={"reasoning_content": reasoning},
            )
        return AIMessage(content=reply[:end])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        if messages[-1].text.startswith("Review for clarity: "):
            # Give the offline example a visible inference interval.
            await asyncio.sleep(2.5)
        elif self.latency:
            await asyncio.sleep(self.latency)
        return self._generate(messages, stop, **kwargs)

    @staticmethod
    def _usage(messages: list[BaseMessage], reply: AIMessage) -> dict[str, int]:
        """Estimate token usage (about four ASCII characters per token) so offline traces show metrics."""
        def count(text: str) -> int:
            return max(1, round(sum(0.25 if char.isascii() else 1 for char in text))) if text else 0
        prompt = "".join(message.text for message in messages)
        answer = reply.text + "".join(json.dumps(call["args"]) for call in reply.tool_calls)
        usage = {"input_tokens": count(prompt), "output_tokens": count(answer)}
        return {**usage, "total_tokens": usage["input_tokens"] + usage["output_tokens"]}

    def _generate(self, messages, stop=None, run_manager=None, **kwargs: Any) -> ChatResult:
        reply = self._reply(messages, stop)
        reply.usage_metadata = self._usage(messages, reply)
        return ChatResult(generations=[ChatGeneration(message=reply)])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs: Any) -> Iterator[ChatGenerationChunk]:
        reply = self._reply(messages, stop)
        reasoning = (reply.additional_kwargs or {}).get("reasoning_content")
        if isinstance(reasoning, str) and reasoning:
            for start in range(0, len(reasoning), self.chunk_size):
                yield ChatGenerationChunk(
                    message=AIMessageChunk(
                        content="",
                        additional_kwargs={"reasoning_content": reasoning[start:start + self.chunk_size]},
                    )
                )
        for start in range(0, len(reply.text), self.chunk_size):
            yield ChatGenerationChunk(message=AIMessageChunk(content=reply.text[start:start + self.chunk_size]))
        if reply.tool_calls or not reply.text:
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=[
                {"name": call["name"], "args": json.dumps(call["args"]), "id": call["id"], "index": index}
                for index, call in enumerate(reply.tool_calls)
            ]))
        yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=self._usage(messages, reply)))

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs: Any) -> AsyncIterator[ChatGenerationChunk]:
        if self.latency:
            await asyncio.sleep(self.latency)
        # Approximate tokens locally without downloading a tokenizer. Pace to a deadline
        # so chunk processing time is included in the budget.
        clock = asyncio.get_running_loop()
        deadline = clock.time()
        for chunk in self._stream(messages, stop, **kwargs):
            if self.latency:
                text = chunk.message.text or str((chunk.message.additional_kwargs or {}).get("reasoning_content") or "")
                tokens = sum(0.25 if char.isascii() else 1 for char in text)
                deadline += tokens / self.tokens_per_second
                await asyncio.sleep(max(0, deadline - clock.time()))
            yield chunk
