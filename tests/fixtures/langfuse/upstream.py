import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def sse(name, data):
    return (f"event: {name}\n" if name else "") + f"data: {json.dumps(data)}\n\n"


def stream_body(path, body):
    model = body["model"]
    text = "3"
    payload = body.get("messages", body.get("input", []))
    call = bool(body.get("tools")) and not any(
        isinstance(m, dict)
        and (
            m.get("role") == "tool"
            or m.get("type") == "function_call_output"
            or any(
                isinstance(x, dict) and x.get("type") == "tool_result"
                for x in (
                    m.get("content") if isinstance(m.get("content"), list) else []
                )
            )
        )
        for m in payload
    )
    arguments = '{"text":"one two three"}'
    if path.endswith("/chat/completions"):
        base = {
            "id": "chatcmpl-fixture",
            "object": "chat.completion.chunk",
            "created": int(time.time()),
            "model": model,
        }

        def choice(delta, done=None):
            return sse(
                "",
                {
                    **base,
                    "choices": [{"index": 0, "delta": delta, "finish_reason": done}],
                },
            )

        delta = (
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call_fixture",
                        "type": "function",
                        "function": {"name": "count_words", "arguments": arguments},
                    }
                ]
            }
            if call
            else {"content": text}
        )
        return [
            choice({"role": "assistant"}),
            choice(delta),
            choice({}, "tool_calls" if call else "stop"),
            sse(
                "",
                {
                    **base,
                    "choices": [],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 2,
                        "total_tokens": 12,
                    },
                },
            ),
            "data: [DONE]\n\n",
        ]
    if path.endswith("/messages"):
        msg = {
            "id": "msg_fixture",
            "type": "message",
            "role": "assistant",
            "model": model,
            "content": [],
            "stop_reason": None,
            "stop_sequence": None,
            "usage": {"input_tokens": 10, "output_tokens": 0},
        }
        piece = (
            {
                "type": "tool_use",
                "id": "toolu_fixture",
                "name": "count_words",
                "input": {},
            }
            if call
            else {"type": "text", "text": ""}
        )
        delta = (
            {"type": "input_json_delta", "partial_json": arguments}
            if call
            else {"type": "text_delta", "text": text}
        )
        events = [
            {"type": "message_start", "message": msg},
            {"type": "content_block_start", "index": 0, "content_block": piece},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {
                "type": "message_delta",
                "delta": {
                    "stop_reason": "tool_use" if call else "end_turn",
                    "stop_sequence": None,
                },
                "usage": {"output_tokens": 2},
            },
            {"type": "message_stop"},
        ]
        return [sse(e["type"], e) for e in events]
    item = (
        {
            "id": "fc_fixture",
            "type": "function_call",
            "call_id": "call_fixture",
            "name": "count_words",
            "arguments": arguments,
            "status": "completed",
        }
        if call
        else {
            "id": "msg_fixture",
            "type": "message",
            "role": "assistant",
            "status": "completed",
            "content": [{"type": "output_text", "text": text, "annotations": []}],
        }
    )
    response = {
        "id": "resp_fixture",
        "object": "response",
        "created_at": int(time.time()),
        "model": model,
        "status": "completed",
        "output": [item],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {"input_tokens": 10, "output_tokens": 2, "total_tokens": 12},
    }
    pending = {**item, "status": "in_progress"}
    if call:
        pending["arguments"] = ""
        delta = [
            {
                "type": "response.function_call_arguments.delta",
                "item_id": item["id"],
                "output_index": 0,
                "delta": arguments,
            }
        ]
    else:
        pending["content"] = []
        delta = [
            {
                "type": "response.content_part.added",
                "item_id": item["id"],
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": "", "annotations": []},
            },
            {
                "type": "response.output_text.delta",
                "item_id": item["id"],
                "output_index": 0,
                "content_index": 0,
                "delta": text,
            },
        ]
    events = [
        {
            "type": "response.created",
            "response": {**response, "status": "in_progress", "output": []},
        },
        {"type": "response.output_item.added", "output_index": 0, "item": pending},
        *delta,
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.completed", "response": response},
    ]
    return [sse(e["type"], {**e, "sequence_number": i}) for i, e in enumerate(events)]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        model = (
            {
                "id": "claude-sonnet-4-6",
                "type": "model",
                "display_name": "Fixture Claude",
                "created_at": "2026-01-01T00:00:00Z",
            }
            if "anthropic-version" in self.headers
            else {
                "id": "gpt-4.1-mini",
                "object": "model",
                "created": 0,
                "owned_by": "fixture",
            }
        )
        data = json.dumps(
            {
                "object": "list",
                "data": [model],
                "has_more": False,
                "first_id": model["id"],
                "last_id": model["id"],
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        path = self.path.split("?")[0]
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if path not in {"/v1/chat/completions", "/v1/responses", "/v1/messages"}:
            self.send_error(404)
            return
        if not body.get("stream"):
            model = body["model"]
            if path.endswith("/chat/completions"):
                data = {
                    "id": "chatcmpl-test",
                    "object": "chat.completion",
                    "created": 0,
                    "model": model,
                    "choices": [
                        {
                            "index": 0,
                            "message": {"role": "assistant", "content": "3"},
                            "finish_reason": "stop",
                        }
                    ],
                }
            elif path.endswith("/messages"):
                data = {
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": model,
                    "content": [{"type": "text", "text": "3"}],
                    "stop_reason": "end_turn",
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                }
            else:
                data = {
                    "id": "resp_test",
                    "object": "response",
                    "created_at": 0,
                    "model": model,
                    "status": "completed",
                    "output": [
                        {
                            "type": "message",
                            "id": "msg_test",
                            "role": "assistant",
                            "status": "completed",
                            "content": [
                                {"type": "output_text", "text": "3", "annotations": []}
                            ],
                        }
                    ],
                    "parallel_tool_calls": True,
                    "tool_choice": "auto",
                    "tools": [],
                }
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for frame in stream_body(path, body):
            time.sleep(0.01)
            self.wfile.write(frame.encode())
            self.wfile.flush()


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
