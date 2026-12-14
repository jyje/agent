"""Run the offline review through a disposable API and query the local Langfuse lab."""

import argparse
import json
import re
import subprocess
import time
from urllib.parse import quote
from uuid import UUID

import httpx

from scripts.check_langfuse_gateway import serve_api
from scripts.langfuse_lab import DEFAULT_PROJECT, Lab, settings


def configuration(lab: Lab) -> dict[str, str]:
    values = settings(lab)
    secret = values["LANGFUSE_INIT_PROJECT_SECRET_KEY"]
    project = values["LANGFUSE_INIT_PROJECT_ID"]
    return {
        "LANGFUSE_PUBLIC_KEY": values["LANGFUSE_INIT_PROJECT_PUBLIC_KEY"],
        "LANGFUSE_SECRET_KEY": secret,
        "LANGFUSE_BASE_URL": lab.web,
        "OTEL_EXPORTER_OTLP_TRACES_ENDPOINT": lab.web + "/api/public/otel/v1/traces",
        "OTEL_EXPORTER_OTLP_TRACES_HEADERS": (
            f"Authorization={quote('Bearer ' + secret, safe='')},langfuse-project-id={quote(project, safe='')},"
            "x-langfuse-ingestion-version=4"
        ),
        "AGENT_EXECUTION_MODE": "direct", "LLM_PROVIDER": "fake",
    }


def wait_for(client, path, status):
    for _ in range(150):
        state = client.get(path).raise_for_status().json()
        if state["status"] == status:
            return state
        time.sleep(0.2)
    raise TimeoutError(status)


def stored_scores(lab, run):
    # v4 events_only accepts score writes but disables both public score GETs.
    # Inspect the persisted row in the isolated local Compose project instead.
    sql = (
        "SELECT value FROM scores FINAL WHERE project_id='agent-traces' AND "
        f"id='{UUID(run['id'])}' AND trace_id='{UUID(run['trace_id']).hex}' "
        "AND name='user-feedback' AND is_deleted=0"
    )
    return subprocess.check_output([
        "docker", "exec", lab.project + "-clickhouse-1", "sh", "-c",
        'clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "$1"',
        "sh", sql,
    ], text=True, timeout=30).splitlines()


def verify(lab):
    config = configuration(lab)
    with serve_api(config, None) as url, httpx.Client(base_url=url, timeout=30) as client:
        for _ in range(35):
            try:
                if client.get("/health", timeout=1).is_success:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        else:
            raise TimeoutError("FastAPI was not ready")
        headers = {"X-Orbit-Provider": "fake"}
        run = client.post("/runs", headers=headers, json={
            "kind": "chat", "prompt": "Plan and run an AI review: Check the release notes.",
        }).raise_for_status().json()
        path = "/runs/" + run["id"]
        wait_for(client, path, "waiting")
        client.post(path + "/resume", headers=headers, json={"approved": True}).raise_for_status()
        wait_for(client, path, "completed")
        for value in [0, 1]:
            rating = client.post(path + "/feedback", json={"value": value}).raise_for_status().json()
            assert rating["sync"] == "sent", rating
        follow = client.post("/runs", headers=headers, json={
            "kind": "chat", "prompt": "Count words in one two", "thread_id": run["thread_id"],
        }).raise_for_status().json()
        wait_for(client, "/runs/" + follow["id"], "completed")
    auth = (config["LANGFUSE_PUBLIC_KEY"], config["LANGFUSE_SECRET_KEY"])
    with httpx.Client(base_url=lab.web, auth=auth, timeout=10) as client:
        for _ in range(45):
            time.sleep(1)
            rows = client.get("/api/public/v2/observations", params={
                "sessionId": run["thread_id"], "fields": "core,basic", "limit": 50,
            }).raise_for_status().json()["data"]
            traces = {r["traceId"] for r in rows if r["sessionId"] == run["thread_id"]}
            names = {r["name"] for r in rows if r["traceId"] == run["trace_id"]}
            if not {run["trace_id"], follow["trace_id"]} <= traces or not {
                "agent.approval", "agent.run", "tool.write_todos", "model.generate", "task.llm_review", "agent.feedback",
            } <= names:
                continue
            if stored_scores(lab, run) == ["1"]:
                return {"session": run["thread_id"], "traces": sorted(traces), "observations": len(rows),
                        "score": 1, "names": sorted(names)}
        raise RuntimeError(f"Missing session, observations or updated feedback ({len(rows)} rows)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default=DEFAULT_PROJECT)
    parser.add_argument("--port-base", default=18320, type=int)
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", args.project) or not 1024 <= args.port_base <= 65533:
        parser.error("Invalid lab project or port")
    print(json.dumps(verify(Lab(args.project, args.port_base)), indent=2))
