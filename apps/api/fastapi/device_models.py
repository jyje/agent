"""Isolated CLI/SDK sessions. Native tools are disabled, Agent owns tool execution."""

import asyncio
import json
import os
import re
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from .device_store import write_private
from uuid import uuid4

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.messages.ai import add_usage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr


def _extract_json_string_field(buf: str, key: str) -> str:
    """Incrementally decode a JSON string field value from a partial JSON object buffer."""
    marker = f'"{key}"'
    pos = buf.find(marker)
    if pos < 0:
        return ""
    idx = pos + len(marker)
    length = len(buf)
    while idx < length and buf[idx] in " \t\r\n":
        idx += 1
    if idx >= length or buf[idx] != ":":
        return ""
    idx += 1
    while idx < length and buf[idx] in " \t\r\n":
        idx += 1
    if idx >= length or buf[idx] != '"':
        return ""
    idx += 1
    out: list[str] = []
    while idx < length:
        ch = buf[idx]
        if ch == '"':
            break
        if ch == "\\":
            if idx + 1 >= length:
                break
            nxt = buf[idx + 1]
            if nxt == "u":
                if idx + 6 > length:
                    break
                try:
                    out.append(chr(int(buf[idx + 2 : idx + 6], 16)))
                except ValueError:
                    break
                idx += 6
                continue
            out.append({"n": "\n", "r": "\r", "t": "\t", '"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f"}.get(nxt, nxt))
            idx += 2
            continue
        out.append(ch)
        idx += 1
    return "".join(out)


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str
    tool: str
    arguments_json: str
    _usage: dict | None = PrivateAttr(default=None)

    @classmethod
    def parse_reply(cls, text, usage):
        reply = cls.model_validate_json(text)
        if usage and "inputTokens" in usage and "outputTokens" in usage:
            inputs, outputs = int(usage["inputTokens"]), int(usage["outputTokens"])
            reply._usage = {"input_tokens": inputs, "output_tokens": outputs, "total_tokens": inputs + outputs}
        return reply


class DeviceModel(BaseChatModel):
    backend: object = Field(exclude=True, repr=False)
    model_name: str
    functions: list[dict] = Field(default_factory=list)

    @property
    def _llm_type(self):
        return "jyje-agent-device"

    def bind_tools(self, tools, **kwargs):
        functions = [convert_to_openai_tool(t)["function"] for t in tools]
        return self.model_copy(update={"functions": functions})

    def _generate(self, *args, **kwargs):
        raise NotImplementedError("Device inference requires async execution.")

    def _format_prompt(self, messages):
        transcript = [{"role": m.type, "content": m.text, "name": m.name,
                       "calls": getattr(m, "tool_calls", [])} for m in messages]
        return (
            "Answer the conversation in JSON. Return text with tool='' and arguments_json='{}' for a final "
            "answer, or request exactly one listed function with arguments_json encoded as a JSON string. "
            "Do not run tools yourself. The application executes them.\n"
            + json.dumps({"functions": self.functions, "conversation": transcript}, ensure_ascii=False)
        )

    def _validated_calls(self, reply: Reply):
        calls = []
        if reply.tool:
            if reply.tool not in {fn["name"] for fn in self.functions}:
                raise ValueError("Unregistered function")
            calls.append({"name": reply.tool, "args": json.loads(reply.arguments_json), "id": str(uuid4())})
        return calls

    async def _agenerate(self, messages, **kwargs):
        prompt = self._format_prompt(messages)
        usage = None
        async with asyncio.timeout(120):
            for last in (False, True):
                reply = await self.backend.complete(self.model_name, prompt)
                usage = add_usage(usage, reply._usage) if reply._usage else usage
                # Some models leave the text or the arguments blank now and then. Ask once more.
                try:
                    calls = self._validated_calls(reply)
                except json.JSONDecodeError:
                    if last:
                        raise
                    continue
                if calls or reply.text.strip():
                    break
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=reply.text, tool_calls=calls, usage_metadata=usage))])

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        if not hasattr(self.backend, "stream_complete"):
            result = await self._agenerate(messages, **kwargs)
            msg = result.generations[0].message
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content=msg.content,
                    tool_call_chunks=[
                        {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                        for i, c in enumerate(getattr(msg, "tool_calls", []))
                    ],
                    usage_metadata=getattr(msg, "usage_metadata", None),
                )
            )
            return

        prompt = self._format_prompt(messages)
        streamed_text = ""
        async with asyncio.timeout(120):
            async for kind, payload in self.backend.stream_complete(self.model_name, prompt):
                if kind == "reasoning" and payload:
                    yield ChatGenerationChunk(
                        message=AIMessageChunk(content="", additional_kwargs={"reasoning_content": payload})
                    )
                elif kind == "text" and payload:
                    streamed_text += payload
                    yield ChatGenerationChunk(message=AIMessageChunk(content=payload))
                elif kind == "done":
                    reply = payload
                    calls = self._validated_calls(reply)
                    remainder = ""
                    if reply.text and not streamed_text:
                        remainder = reply.text
                    elif reply.text and reply.text.startswith(streamed_text):
                        remainder = reply.text[len(streamed_text):]
                    yield ChatGenerationChunk(
                        message=AIMessageChunk(
                            content=remainder,
                            tool_call_chunks=[
                                {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                                for i, c in enumerate(calls)
                            ],
                            usage_metadata=reply._usage,
                        )
                    )


class Codex:
    def __init__(self, directory=None):
        self.directory = directory
        self.home = TemporaryDirectory(prefix="jyje-agent-codex-")
        self.process = None
        self.lock = asyncio.Lock()

    async def send(self, msg):
        self.process.stdin.write(json.dumps(msg).encode() + b"\n")
        await self.process.stdin.drain()

    async def receive(self):
        while True:
            msg = json.loads(await self.process.stdout.readline())
            if "method" not in msg or "id" not in msg:
                return msg
            await self.send({"id": msg["id"], "error": {"code": -32601, "message": "Disabled"}})

    async def rpc(self, method, params):
        request = str(uuid4())
        await self.send({"method": method, "id": request, "params": params})
        while True:
            msg = await self.receive()
            if msg.get("id") == request:
                if "error" in msg:
                    raise RuntimeError("Codex request failed")
                return msg["result"]

    def save(self):
        if self.directory:
            source = Path(self.home.name) / "auth.json"
            if source.is_file():
                write_private(self.directory / "auth.json", source.read_bytes())

    async def restore(self):
        source = self.directory / "auth.json"
        if not source.is_file() or source.is_symlink():
            return False
        write_private(Path(self.home.name) / "auth.json", source.read_bytes())
        await self.start()
        return bool((await self.rpc("account/read", {"refreshToken": False})).get("account"))

    async def start(self):
        env = {"HOME": self.home.name, "CODEX_HOME": self.home.name, "PATH": os.environ["PATH"]}
        self.process = await asyncio.create_subprocess_exec(
            shutil.which("codex") or "codex", "-c", 'cli_auth_credentials_store="file"',
            "-c", 'web_search="disabled"', "-c", "features.shell_tool=false", "app-server",
            cwd=self.home.name, env=env, limit=4_000_000, stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        )
        await self.rpc("initialize", {"clientInfo": {"name": "jyje-agent", "version": "0.1.0"}})
        await self.send({"method": "initialized"})

    async def login(self):
        await self.start()
        info = await self.rpc("account/login/start", {"type": "chatgptDeviceCode"})
        self.login_id = info["loginId"]
        return info["verificationUrl"], info["userCode"]

    async def authorize(self):
        while True:
            msg = await self.receive()
            if msg.get("method") == "account/login/completed" and msg["params"]["loginId"] == self.login_id:
                if not msg["params"]["success"]:
                    raise RuntimeError("Device login failed")
                return

    async def models(self):
        async with self.lock:
            items = {}
            cursor = None
            while True:
                page = await self.rpc("model/list", {"cursor": cursor, "includeHidden": False})
                items.update({m["model"]: m["displayName"] for m in page["data"] if not m["hidden"]})
                cursor = page.get("nextCursor")
                if not cursor:
                    return items

    async def complete(self, model, prompt):
        reply = None
        async for kind, payload in self.stream_complete(model, prompt):
            if kind == "done":
                reply = payload
        if reply is None:
            raise RuntimeError("Codex turn did not complete")
        return reply

    async def stream_complete(self, model, prompt):
        async with self.lock:
            result = await self.rpc("thread/start", {
                "model": model, "ephemeral": True, "sandbox": "read-only", "approvalPolicy": "never",
                "baseInstructions": "You are an inference backend. Never use filesystem, shell or network tools.",
            })
            thread = result["thread"]["id"]
            turn = await self.rpc("turn/start", {
                "threadId": thread, "input": [{"type": "text", "text": prompt}],
                "outputSchema": Reply.model_json_schema(),
            })
            answer = ""
            raw_delta_buf = ""
            emitted_text_len = 0
            usage = None
            while True:
                event = await self.receive()
                data = event.get("params", {})
                if data.get("threadId") != thread:
                    continue
                method = event.get("method")
                if method == "thread/tokenUsage/updated":
                    usage = data.get("tokenUsage", {}).get("total")
                elif method in ("item/reasoning/summaryTextDelta", "item/reasoning/textDelta"):
                    delta = data.get("delta") or ""
                    if isinstance(delta, str) and delta:
                        yield ("reasoning", delta)
                elif method == "item/agentMessage/delta":
                    delta = data.get("delta") or ""
                    if isinstance(delta, str) and delta:
                        raw_delta_buf += delta
                        extracted = _extract_json_string_field(raw_delta_buf, "text")
                        if len(extracted) > emitted_text_len:
                            yield ("text", extracted[emitted_text_len:])
                            emitted_text_len = len(extracted)
                elif method == "item/completed" and data["item"]["type"] == "agentMessage":
                    answer = data["item"]["text"]
                elif method == "turn/completed" and data["turn"]["id"] == turn["turn"]["id"]:
                    if data["turn"]["status"] != "completed":
                        raise RuntimeError("Codex turn failed")
                    self.save()
                    yield ("done", Reply.parse_reply(answer, usage))
                    return

    async def close(self):
        if self.process and self.process.returncode is None:
            self.process.kill()
            await self.process.wait()
        self.home.cleanup()


class IncompatibleCLI(Exception):
    """The Copilot CLI and the pinned SDK speak different protocol versions."""

    def __init__(self):
        super().__init__(
            "This Copilot CLI does not match the installed SDK. Run "
            "`python -m copilot download-runtime` in the API environment, restart the API, then reconnect."
        )


def copilot_cli() -> str | None:
    return os.getenv("COPILOT_CLI_PATH") or shutil.which("copilot")


def copilot_runtime() -> str | None:
    """Prefer the runtime built for the pinned SDK. It runs models but has no login command."""
    from copilot._cli_download import get_cache_dir
    from copilot._cli_version import CLI_VERSION

    if path := os.getenv("COPILOT_CLI_PATH"):
        return path
    for name in ("copilot-runtime", "copilot-runtime.exe"):
        # The SDK moves a complete bundle into place, so the file implies the rest of it.
        for runtime in get_cache_dir(CLI_VERSION).glob(f"prebuilds/*/{name}"):
            return str(runtime)
    return copilot_cli()


def check_cli_version(installed: str, required: str | None) -> None:
    def release(version: str) -> tuple[int, ...]:
        return tuple(int(part) for part in re.findall(r"\d+", version.partition("-")[0]))

    # Older CLIs sign in and list models, but their replies never reach the SDK.
    if required and release(installed) < release(required):
        raise IncompatibleCLI


class Copilot:
    def __init__(self, token=None, directory=None):
        from copilot import CopilotClient, RuntimeConnection

        self.directory = directory
        self.home = TemporaryDirectory(prefix="jyje-agent-copilot-")
        base = str(directory / "cli") if directory and not token else self.home.name
        if directory and not token:
            Path(base).mkdir(mode=0o700, exist_ok=True)
            if Path(base).is_symlink():
                raise ValueError("Invalid CLI home")
        self.login_process = None
        self.login_terminal = None
        self.login_output = b""
        self.env = {
            "HOME": self.home.name, "COPILOT_HOME": base, "PATH": os.environ["PATH"],
            "COPILOT_DISABLE_KEYTAR": "1", "NO_COLOR": "1", "BROWSER": "false", "TERM": "dumb",
        }
        self.client = CopilotClient(
            github_token=token, use_logged_in_user=token is None, working_directory=self.home.name,
            base_directory=base, env=self.env,
            connection=RuntimeConnection.for_stdio(path=copilot_runtime()),
        )

    async def login(self):
        # The SDK uses the same private COPILOT_HOME as the login process.
        # The keychain stays disabled so logins never mix through a shared store. The CLI then
        # offers plaintext storage in that private home, but only on a terminal, so run it on one.
        command = (copilot_cli() or "copilot", "login")
        try:
            import pty
        except ImportError:
            pty = None
        if pty is None:
            self.login_process = await asyncio.create_subprocess_exec(
                *command, cwd=self.home.name, env=self.env, stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
            )
        else:
            self.login_terminal, child = pty.openpty()
            try:
                self.login_process = await asyncio.create_subprocess_exec(
                    *command, cwd=self.home.name, env=self.env,
                    stdin=child, stdout=child, stderr=child, start_new_session=True,
                )
            finally:
                os.close(child)
        while chunk := await self._read_login():
            self.login_output += chunk
            match = re.search(
                rb"https://github\.com/login/device\b.*?\b([A-Z0-9]{4}-[A-Z0-9]{4})\b",
                self.login_output, re.S,
            )
            if match:
                self.login_output = self.login_output[match.end():]
                return "https://github.com/login/device", match[1].decode()
        raise RuntimeError("Copilot CLI did not start device authorization")

    async def _read_login(self) -> bytes:
        if self.login_terminal is None:
            return await self.login_process.stdout.read(4096)
        try:
            return await asyncio.to_thread(os.read, self.login_terminal, 4096)
        except OSError:  # Linux reports EIO once the CLI closes its terminal.
            return b""

    async def authorize(self):
        # Keep the terminal open until the CLI has finished writing credentials.
        answered = False
        while True:
            # login() may already have read the prompt together with the device code.
            if not answered and self.login_terminal is not None and re.search(
                rb"Store token in plaintext config file\?", self.login_output
            ):
                os.write(self.login_terminal, b"y\n")
                answered = True
            chunk = await self._read_login()
            if not chunk:
                break
            self.login_output = (self.login_output + chunk)[-4096:]
        code = await self.login_process.wait()
        self._close_terminal()
        if code:
            raise RuntimeError("Copilot device authorization failed")

    def _close_terminal(self):
        if self.login_terminal is not None:
            os.close(self.login_terminal)
            self.login_terminal = None

    async def restore(self):
        return (self.directory / "connected").is_file()

    def save(self):
        if self.directory:
            write_private(self.directory / "connected", b"cli")

    async def models(self):
        from copilot._cli_version import CLI_VERSION

        try:
            await self.client.start()
        except RuntimeError as exc:
            # A newer CLI is refused during the handshake.
            if "protocol version" in str(exc):
                raise IncompatibleCLI from exc
            raise
        check_cli_version((await self.client.get_status()).version, CLI_VERSION)
        if not (await self.client.get_auth_status()).isAuthenticated:
            raise PermissionError("Copilot SDK has no active login")
        return {m.id: m.name for m in await self.client.list_models()
                if not m.policy or m.policy.state != "disabled"}

    async def complete(self, model, prompt):
        from copilot.session import PermissionDecisionUserNotAvailable

        session = await self.client.create_session(
            model=model, available_tools=[], skip_custom_instructions=True,
            on_permission_request=lambda *_: PermissionDecisionUserNotAvailable(),
        )
        usage = {}

        def on_usage(event):
            if event.type.value == "assistant.usage":
                for key, attr in (("inputTokens", "input_tokens"), ("outputTokens", "output_tokens")):
                    count = getattr(event.data, attr, None)
                    if count is not None:
                        usage[key] = usage.get(key, 0) + count

        unsubscribe = session.on(on_usage)
        try:
            response = await session.send_and_wait(prompt, response_schema=Reply, timeout=100)
            return Reply.parse_reply(response.data.content, usage)
        finally:
            unsubscribe()
            await session.disconnect()

    async def close(self):
        try:
            if self.login_process and self.login_process.returncode is None:
                self.login_process.kill()
                await self.login_process.wait()
            self._close_terminal()
            await self.client.stop()
        finally:
            self.home.cleanup()
