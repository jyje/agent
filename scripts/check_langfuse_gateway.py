"""Smoke-test three streamed Langfuse Gateway routes through the FastAPI app."""

import argparse
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import time
from contextlib import contextmanager
from urllib.parse import quote

import httpx

from scripts.compose_lab import ROOT


def read_run(client: httpx.Client, trace_id: str) -> dict:
    started = time.perf_counter()
    response = client.post(
        "/runs",
        headers={"traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01"},
        json={
            "kind": "chat",
            "prompt": "Use count_words on exactly 'one two three', then reply only with the number.",
        },
    )
    response.raise_for_status()
    run_id = response.json()["id"]
    first_text = None
    snapshots = 0
    final = {}
    with client.stream("GET", f"/runs/{run_id}/events") as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if line.startswith("data: "):
                final = json.loads(line[6:])
                snapshots += 1
                if final["output"] and first_text is None:
                    first_text = round((time.perf_counter() - started) * 1000)
    if final.get("status") != "completed" or "count_words" not in final.get(
        "tools", []
    ):
        raise RuntimeError(
            f"Expected completed tool-calling run, got {final.get('status')} for {run_id}"
        )
    if not re.fullmatch(r"3[.!]?", final["output"].strip()):
        raise RuntimeError(f"Unexpected tool result for {run_id}")
    return {
        "run_id": run_id,
        "trace_id": trace_id,
        "first_text_ms": first_text,
        "total_ms": round((time.perf_counter() - started) * 1000),
        "sse_snapshots": snapshots,
    }


def read_pipeline(client: httpx.Client) -> dict:
    trace_id = secrets.token_hex(16)
    response = client.post(
        "/runs",
        headers={"traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01"},
        json={"kind": "pipeline", "prompt": "one   two"},
    )
    response.raise_for_status()
    run_id = response.json()["id"]
    path = f"/runs/{run_id}"
    for _ in range(60):
        state = client.get(path)
        state.raise_for_status()
        if state.json()["status"] == "waiting":
            break
        time.sleep(0.05)
    else:
        raise RuntimeError(f"Pipeline did not reach approval: {run_id}")

    # Resume is a separate HTTP request without the original traceparent.
    client.post(path + "/resume", json={"approved": True}).raise_for_status()
    final = {}
    with client.stream("GET", path + "/events") as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if line.startswith("data: "):
                final = json.loads(line[6:])
    assert final.get("status") == "completed" and final["output"] == "one two"
    return {"run_id": run_id, "trace_id": trace_id}


def trace_rows(client: httpx.Client, trace_id: str, *, pipeline: bool = False) -> dict:
    child_name = "agent.approval" if pipeline else "tool.count_words"
    for _ in range(60):
        response = client.get(
            "/api/public/v2/observations",
            params={
                "traceId": trace_id,
                "fields": "core,basic,usage,metadata",
                "limit": 50,
            },
        )
        response.raise_for_status()
        rows = response.json()["data"]
        by_name = {row["name"]: row for row in rows}
        generations = [row for row in rows if row["type"].upper() == "GENERATION"]
        if not {"POST /runs", "agent.run", child_name} <= by_name.keys() or (
            not pipeline and len(generations) < 2
        ):
            time.sleep(0.5)
            continue
        root, run, child = (
            by_name[name] for name in ("POST /runs", "agent.run", child_name)
        )
        assert len(generations) == (0 if pipeline else 2), (
            "Unexpected number of model calls"
        )
        assert all(
            row["traceId"] == trace_id for row in [root, run, child, *generations]
        )
        assert run["parentObservationId"] == root["id"]
        assert child["parentObservationId"] == run["id"]
        assert all(row["parentObservationId"] == run["id"] for row in generations)
        assert all(row["usageDetails"] for row in generations), (
            "Expected model usage in both observations"
        )
        result = {"api_span": root["id"], "run_span": run["id"]}
        if pipeline:
            assert child["metadata"]["attributes.agent.approval.approved"] is True
            return {**result, "approval_span": child["id"]}
        assert child["type"].upper() == "TOOL"
        return {
            **result,
            "tool_span": child["id"],
            "gateway_observations": [row["id"] for row in generations],
        }
    raise RuntimeError(
        f"Timed out waiting for Langfuse observations in trace {trace_id}"
    )


@contextmanager
def serve_api(configuration: dict[str, str], docker_network: str | None):
    env = {**os.environ, **configuration}
    env.pop("LLM_AUTH_TOKEN", None)
    if docker_network:
        container = subprocess.check_output(
            [
                "docker",
                "run",
                "--detach",
                "--rm",
                "--pull",
                "never",
                "--network",
                docker_network,
                "--publish",
                "127.0.0.1::8000",
                *(argument for key in configuration for argument in ("--env", key)),
                "agent-workbench-api:local",
            ],
            cwd=ROOT,
            env=env,
            text=True,
            timeout=30,
        ).strip()
        try:
            address = subprocess.check_output(
                ["docker", "port", container, "8000/tcp"], text=True, timeout=10
            ).strip()
            yield f"http://{address}"
        finally:
            subprocess.run(
                ["docker", "stop", "--time", "30", container],
                check=True,
                timeout=40,
                stdout=subprocess.DEVNULL,
            )
        return

    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "apps.api.fastapi.main:app",
                "--fd",
                str(listener.fileno()),
                "--log-level",
                "warning",
            ],
            env=env,
            pass_fds=(listener.fileno(),),
        )
        try:
            yield url
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=40)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


def measure(
    gateway: str,
    web: str,
    route: str,
    model: str,
    *,
    check_approval: bool = False,
    docker_network: str | None = None,
) -> dict:
    anthropic = route == "messages"
    trace_id = secrets.token_hex(16)
    inference_url = "http://langfuse-ai-gateway:3031" if docker_network else gateway
    telemetry_url = "http://langfuse-web:3000" if docker_network else web
    configuration = {
        "AGENT_EXECUTION_MODE": "direct",
        "LLM_PROVIDER": "anthropic-compatible" if anthropic else "openai-compatible",
        "LLM_MODEL": model,
        "LLM_BASE_URL": inference_url + ("/anthropic" if anthropic else "/openai/v1"),
        "LLM_OPENAI_API": "responses" if route == "responses" else "chat-completions",
        "LLM_API_KEY": os.environ["LANGFUSE_GATEWAY_KEY"],
        "AGENT_FORWARD_TRACE_CONTEXT": "1",
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": telemetry_url
        + "/api/public/otel/v1/traces",
        "OTEL_EXPORTER_OTLP_TRACES_HEADERS": (
            f"Authorization={quote('Bearer ' + os.environ['LANGFUSE_SECRET_KEY'], safe='')},"
            f"langfuse-project-id={quote(os.environ['LANGFUSE_PROJECT_ID'], safe='')},"
            "x-langfuse-ingestion-version=4"
        ),
    }
    with (
        serve_api(configuration, docker_network) as url,
        httpx.Client(base_url=url, timeout=35) as client,
    ):
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                if client.get("/health", timeout=1).is_success:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError("FastAPI readiness timed out")
        result = read_run(client, trace_id)
        approval = read_pipeline(client) if check_approval else None

    with httpx.Client(
        base_url=web,
        timeout=10,
        auth=(os.environ["LANGFUSE_PUBLIC_KEY"], os.environ["LANGFUSE_SECRET_KEY"]),
    ) as client:
        result = {"route": route, **result, **trace_rows(client, trace_id)}
        if approval:
            result["pipeline"] = {
                **approval,
                **trace_rows(client, approval["trace_id"], pipeline=True),
            }
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--gateway", required=True, help="Gateway origin without a namespace"
    )
    parser.add_argument("--web", required=True, help="Langfuse Web origin")
    parser.add_argument(
        "--docker-network",
        help="Use the deployment API image on this Langfuse Compose network",
    )
    parser.add_argument(
        "--openai-model",
        required=True,
        help="A Gateway model ID for Chat Completions and Responses",
    )
    parser.add_argument(
        "--anthropic-model", required=True, help="A Gateway model ID for Messages"
    )
    args = parser.parse_args()
    for route in ("chat-completions", "responses", "messages"):
        model = args.anthropic_model if route == "messages" else args.openai_model
        print(
            json.dumps(
                measure(
                    args.gateway.rstrip("/"),
                    args.web.rstrip("/"),
                    route,
                    model,
                    check_approval=route == "chat-completions",
                    docker_network=args.docker_network,
                )
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
