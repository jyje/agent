"""Shared message, reasoning, tool-call, and usage normalization across runtimes."""

from __future__ import annotations

import json
from typing import Any

ROLE_MAP = {
    "human": "user",
    "user": "user",
    "ai": "assistant",
    "assistant": "assistant",
    "aimessagechunk": "assistant",
    "tool": "tool",
    "system": "system",
    "developer": "system",
}


def json_safe(value: object) -> Any:
    try:
        return json.loads(json.dumps(value, ensure_ascii=False, default=str))
    except (TypeError, ValueError):
        return str(value)


def normalize_role(raw_role: object) -> str:
    value = str(raw_role or "unknown").strip().lower()
    return ROLE_MAP.get(value, value)


def tool_result_text(content: object) -> str:
    return content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, default=str)


def normalize_tool_call(call: dict) -> dict[str, Any]:
    """Normalize LangChain or OpenAI tool_call dicts to OTel/Langfuse function-call format."""
    if isinstance(call.get("function"), dict):
        fn = call["function"]
        args = fn.get("arguments", "{}")
        if not isinstance(args, str):
            args = json.dumps(json_safe(args), ensure_ascii=False)
        return {
            "id": str(call["id"]) if call.get("id") is not None else None,
            "type": str(call.get("type") or "function"),
            "function": {
                "name": str(fn.get("name") or ""),
                "arguments": args,
            },
        }
    name = str(call.get("name") or "")
    raw_args = call.get("args", {})
    args_str = (
        raw_args
        if isinstance(raw_args, str)
        else json.dumps(json_safe(raw_args), ensure_ascii=False)
    )
    return {
        "id": str(call["id"]) if call.get("id") is not None else None,
        "type": "function",
        "function": {
            "name": name,
            "arguments": args_str,
        },
    }


def extract_reasoning_text(raw: object) -> str:
    """Extract incremental or complete reasoning/thinking text across providers."""
    parts: list[str] = []
    if isinstance(raw, dict):
        add = raw.get("additional_kwargs") if isinstance(raw.get("additional_kwargs"), dict) else raw
        content = raw.get("content")
    else:
        add = getattr(raw, "additional_kwargs", None) or {}
        content = getattr(raw, "content", None)

    if isinstance(add, dict):
        rc = add.get("reasoning_content")
        if isinstance(rc, str) and rc:
            parts.append(rc)
        r = add.get("reasoning")
        if isinstance(r, str) and r:
            parts.append(r)
        elif isinstance(r, dict):
            summary = r.get("summary")
            if isinstance(summary, str) and summary:
                parts.append(summary)
            elif isinstance(summary, list):
                for item in summary:
                    if isinstance(item, dict) and isinstance(item.get("text"), str):
                        parts.append(item["text"])
                    elif isinstance(item, str):
                        parts.append(item)
            elif isinstance(r.get("text"), str) and r["text"]:
                parts.append(r["text"])

    if isinstance(content, list):
        for block in content:
            if not isinstance(block, dict):
                continue
            btype = str(block.get("type") or "").lower()
            if btype in {"thinking", "reasoning", "thought"}:
                for key in ("thinking", "reasoning", "thought", "text"):
                    val = block.get(key)
                    if isinstance(val, str) and val:
                        parts.append(val)
                        break
                summary = block.get("summary")
                if isinstance(summary, list):
                    for item in summary:
                        if isinstance(item, dict) and isinstance(item.get("text"), str):
                            parts.append(item["text"])
    return "".join(parts)


def extract_message_text(raw: object) -> str:
    """Extract plain assistant text from a LangChain message/chunk or serialized dict."""
    if hasattr(raw, "text"):
        val = raw.text
        if isinstance(val, str):
            return val
    content = raw.get("content") if isinstance(raw, dict) else getattr(raw, "content", "")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        pieces: list[str] = []
        for block in content:
            if isinstance(block, str):
                pieces.append(block)
            elif isinstance(block, dict):
                btype = str(block.get("type") or "").lower()
                if btype in {"thinking", "reasoning", "thought"}:
                    continue
                if isinstance(block.get("text"), str):
                    pieces.append(block["text"])
        return "".join(pieces)
    return ""


def _field(message: object, name: str) -> object:
    return message.get(name) if isinstance(message, dict) else getattr(message, name, None)


def messages_of_last_turn(messages: list[object]) -> list[object]:
    """The messages after the last prompt. A thread also holds the turns before it."""
    for index in range(len(messages) - 1, -1, -1):
        if normalize_role(_field(messages[index], "type") or _field(messages[index], "role")) == "user":
            return messages[index + 1 :]
    return list(messages)


def answering_model(messages: list[object]) -> str | None:
    """The model that wrote the last answer, as its provider reports it."""
    for message in reversed(messages):
        metadata = _field(message, "response_metadata")
        if isinstance(metadata, dict):
            # Anthropic reports `model`; OpenAI-compatible APIs report `model_name`.
            name = metadata.get("model_name") or metadata.get("model")
            if isinstance(name, str) and name:
                return name
    return None


def summarize_message_usage(messages: list[object]) -> dict[str, int]:
    """Sum token usage metadata across AI messages (used when local spans are absent, e.g. remote)."""
    calls = 0
    input_tokens = 0
    output_tokens = 0
    total_tokens = 0
    for message in messages:
        if normalize_role(_field(message, "type") or _field(message, "role")) != "assistant":
            continue
        usage = _field(message, "usage_metadata")
        if not isinstance(usage, dict):
            continue
        in_tok = int(usage.get("input_tokens") or 0)
        out_tok = int(usage.get("output_tokens") or 0)
        tot_tok = int(usage.get("total_tokens") or (in_tok + out_tok))
        if in_tok or out_tok or tot_tok:
            calls += 1
            input_tokens += in_tok
            output_tokens += out_tok
            total_tokens += tot_tok
    return {
        "calls": calls,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
    }
