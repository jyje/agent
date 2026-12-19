"""Live inference, trace linkage and external-service recovery on the dedicated kind lab."""

import argparse
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from uuid import uuid4

import httpx

from scripts.check_aegra import snapshots
from scripts.check_kind_recovery import KUBE, forward, kubectl, pods
from scripts.check_langfuse_gateway import read_pipeline
from scripts.langfuse_lab import Lab, compose, prepare, provision, settings

LAB = Lab("agent-kind-langfuse", 18360, "qwen2.5-0.5b-instruct")


def setup():
    prepare(LAB)
    compose(
        LAB,
        "up",
        "--pull",
        "never",
        "-d",
        "--wait",
        "--wait-timeout",
        "180",
        "langfuse-web",
        "langfuse-ai-gateway",
        "langfuse-worker",
    )
    provision(LAB)
    config = settings(LAB)
    keys = {
        "LANGFUSE_PUBLIC_KEY": config["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"],
        "LANGFUSE_SECRET_KEY": config["LANGFUSE_INIT_PROJECT_SECRET_KEY"],
        "LANGFUSE_GATEWAY_KEY": (LAB.state / "gateway.key").read_text().strip(),
    }
    payload = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": "agent-langfuse"},
        "stringData": keys,
    }
    subprocess.run(
        [*KUBE, "apply", "--server-side", "-f", "-"],
        input=json.dumps(payload),
        text=True,
        check=True,
    )


def review_plan():
    source, review = str(uuid4()), str(uuid4())
    return {
        "plan": {
            "plan_revision": 1,
            "task_ids": [source, review],
            "dependencies": [{"from_task_id": source, "to_task_id": review}],
        },
        "tasks": [
            {"task_id": key, "content": content, "status": "pending"}
            for key, content in [(source, "Prepare text"), (review, "Review clarity")]
        ],
        "steps": {
            source: {
                "handler": "normalize_text",
                "inputs": {
                    "text": "Due to the fact that it rained, the game was delayed."
                },
            },
            review: {"handler": "llm_review"},
        },
    }


def inference(
    api: httpx.Client,
    kind: str,
    reviewing: Event | None = None,
    *,
    thread_id: str | None = None,
) -> dict:
    payload: dict[str, object] = {
        "kind": kind,
        "prompt": "Name one planet in the solar system. Respond with only its name.",
    }
    if thread_id:
        payload["thread_id"] = thread_id
        payload["prompt"] = "Name a different planet. Respond with only its name."
    if kind == "pipeline":
        payload["prompt"] = "Review a sentence for clarity."
        payload["workflow_execution"] = review_plan()
    run = api.post("/runs", json=payload).raise_for_status().json()
    path = f"/runs/{run['id']}"
    with api.stream("GET", path + "/events", timeout=90) as response:
        history = []
        for item in snapshots(response, deadline=time.monotonic() + 120):
            history.append(item)
            if reviewing and item.get("model_activity") == "Reviewing text":
                reviewing.set()
    final = history[-1]
    print(
        kind,
        run["id"],
        run["trace_id"],
        final["status"],
        len(history),
        "events",
        flush=True,
    )
    if final["status"] == "completed":
        output = final["workflow_brief"] if kind == "pipeline" else final["output"]
        assert output.strip()
        print("Generated:", output[:110], flush=True)
    return final


def observations(web: httpx.Client, trace_id: str) -> list[dict]:
    return (
        web.get(
            "/api/public/v2/observations",
            params={
                "traceId": trace_id,
                "fields": "core,basic,usage,metadata",
                "limit": 100,
            },
        )
        .raise_for_status()
        .json()["data"]
    )


def web_client() -> httpx.Client:
    cfg = settings(LAB)
    return httpx.Client(
        base_url=LAB.web,
        auth=(
            cfg["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"],
            cfg["LANGFUSE_INIT_PROJECT_SECRET_KEY"],
        ),
        timeout=15,
        trust_env=False,
    )


def linked(
    rows: list[dict],
    trace_id: str,
    run_id: str,
    kind: str,
    *,
    thread_id: str | None = None,
) -> bool:
    index = {r["name"]: r for r in rows}
    child = {
        "chat": "aegra.chat",
        "pipeline": "aegra.task.llm_review",
        "approval": "agent.approval",
        "failed": "aegra.task.llm_review",
    }[kind]
    required = {"POST /runs", "agent.run", child}
    if kind in {"pipeline", "failed"}:
        required.add("aegra.task.normalize_text")
    generations = [r for r in rows if r["type"] == "GENERATION"]
    if not required <= index.keys() or (
        kind in {"chat", "pipeline"} and not generations
    ):
        return False
    assert all(r["traceId"] == trace_id for r in rows)
    root, agent, span = [index[name] for name in ("POST /runs", "agent.run", child)]
    assert agent["parentObservationId"] == root["id"]
    assert span["parentObservationId"] == agent["id"]
    assert agent["metadata"]["attributes.agent.run.id"] == run_id
    session = thread_id or run_id
    for row in (agent, span):
        assert row["metadata"]["attributes.session.id"] == session
    if kind == "failed":
        assert agent["level"] == span["level"] == "ERROR"
        assert not generations
    elif kind == "approval":
        assert span["metadata"]["attributes.agent.approval.approved"] is True
        assert not generations
    else:
        if kind == "pipeline":
            assert (
                index["aegra.task.normalize_text"]["parentObservationId"] == agent["id"]
            )
        assert len(generations) == 1
        generation = generations[0]
        assert generation["parentObservationId"] == span["id"]
        assert (
            generation["metadata"]["resourceAttributes.service.name"]
            == "langfuse-ai-gateway"
        )
        usage = generation["usageDetails"]
        assert usage["total"] > 0 and usage["output"] > 0
    return True


def verify(web: httpx.Client, result: dict, kind: str) -> None:
    trace_id = result["trace_id"]
    run_id = result.get("run_id") or result["id"]
    if kind != "approval":
        assert result["status"] == ("failed" if kind == "failed" else "completed")
    deadline = time.monotonic() + 75
    while time.monotonic() < deadline:
        rows = observations(web, trace_id)
        if linked(rows, trace_id, run_id, kind, thread_id=result.get("thread_id")):
            tokens = [
                row["usageDetails"]["total"]
                for row in rows
                if row["type"] == "GENERATION"
            ]
            print(
                f"PASS {kind} {trace_id}: {len(rows)} observations, {tokens} tokens",
                flush=True,
            )
            return
        time.sleep(1)
    raise TimeoutError(f"Incomplete trace {trace_id}")


def wait_ready(url: str) -> None:
    deadline = time.monotonic() + 100
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2, trust_env=False).is_success:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.5)
    raise TimeoutError(url)


@contextmanager
def outage(service: str, *, pause: bool):
    url = (
        LAB.web + "/api/public/health"
        if service == "langfuse-web"
        else LAB.gateway + "/health"
    )
    wait_ready(url)
    compose(LAB, "pause" if pause else "stop", service)
    started = time.monotonic()
    try:
        try:
            response = httpx.get(url, timeout=0.5, trust_env=False)
            assert not response.is_success, "Endpoint still serving traffic"
        except httpx.TransportError:
            pass
        yield
    finally:
        compose(LAB, "unpause" if pause else "start", service)
        wait_ready(url)
        print(f"{service} healthy in {time.monotonic() - started:.2f}s", flush=True)


def recover(api: httpx.Client, web: httpx.Client) -> None:
    # Keep Web unavailable past the normal 5s batch interval. The workflow
    # must complete even when ingestion is unavailable.
    with outage("langfuse-web", pause=True):
        approval = read_pipeline(api)
        time.sleep(5.5)
    verify(web, approval, "approval")

    # A stalled Gateway must not create a second workflow submission.
    with ThreadPoolExecutor(max_workers=1) as pool:
        with outage("langfuse-ai-gateway", pause=True):
            reviewing = Event()
            pending = pool.submit(inference, api, "pipeline", reviewing)
            assert reviewing.wait(timeout=12), "Review node did not start"
            time.sleep(2)
            assert not pending.done()
        verify(web, pending.result(timeout=100), "pipeline")

    # Beyond the SDK's retry budget, report failure and require a new run.
    with outage("langfuse-ai-gateway", pause=False):
        failed = inference(api, "pipeline")
        assert failed["status"] == "failed" and not failed["workflow_brief"]
    verify(web, failed, "failed")
    retried = inference(api, "pipeline")
    assert retried["id"] != failed["id"]
    verify(web, retried, "pipeline")
    assert (
        api.get("/runs/" + failed["id"]).raise_for_status().json()["status"] == "failed"
    )

    # A full Web restart must preserve the completed trace and accept new ones.
    with outage("langfuse-web", pause=False):
        pass
    verify(web, retried, "pipeline")
    verify(web, inference(api, "chat"), "chat")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "check", "recover", "stop"])
    args = parser.parse_args()
    if (
        not __debug__
        or kubectl("get", "nodes", "-o", "name") != "node/jyje-agent-lab-control-plane"
    ):
        raise SystemExit(
            "Use the dedicated single-node kind lab with assertions enabled"
        )
    if args.action == "setup":
        setup()
        return
    if args.action == "stop":
        compose(LAB, "stop")
        return
    with forward(next(iter(pods("api")))) as api, web_client() as web:
        if args.action == "check":
            first = inference(api, "chat")
            verify(web, first, "chat")
            follow_up = inference(api, "chat", thread_id=first["thread_id"])
            assert first["thread_id"] == follow_up["thread_id"]
            assert first["trace_id"] != follow_up["trace_id"]
            verify(web, follow_up, "chat")
            verify(web, inference(api, "pipeline"), "pipeline")
            verify(web, read_pipeline(api), "approval")
        else:
            recover(api, web)


if __name__ == "__main__":
    main()
