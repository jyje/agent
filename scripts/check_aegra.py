"""Exercise the Compose lab through public FastAPI and Aegra endpoints."""

import argparse
import json
import time

import httpx

from scripts.compose_lab import aegra_compose, published_url


def snapshots(response, after=-1, *, deadline=None):
    response.raise_for_status()
    assert response.headers["content-type"].startswith("text/event-stream")
    event_id = None
    for line in response.iter_lines():
        if deadline is not None and time.monotonic() > deadline:
            raise TimeoutError(
                "The SSE stream did not reach a terminal snapshot in time"
            )
        if line.startswith("id: "):
            event_id = int(line[4:])
        if line.startswith("data: "):
            snapshot = json.loads(line[6:])
            assert event_id == snapshot["revision"] > after, snapshot
            after = event_id
            yield snapshot


def pipeline(api, aegra, approved):
    run = (
        api.post("/runs", json={"kind": "pipeline", "prompt": "one   two"})
        .raise_for_status()
        .json()
    )
    run_id = run["id"]
    path = f"/runs/{run_id}"
    upstream = f"/threads/{run['thread_id']}"
    with api.stream("GET", f"{path}/events") as response:
        for waiting in snapshots(response):
            if waiting["status"] != "running":
                break
    assert waiting["status"] == "waiting" and waiting["approval"] == "one two", waiting
    checkpoint = aegra.get(f"{upstream}/state").raise_for_status().json()
    assert checkpoint["values"]["draft"] == "one two"
    assert checkpoint["next"] == ["review"], checkpoint

    cursor = waiting["revision"]
    with api.stream(
        "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
    ) as response:
        api.post(f"{path}/resume", json={"approved": approved}).raise_for_status()
        resumed = list(snapshots(response, after=cursor))
    final = resumed[-1]
    assert final["status"] == ("completed" if approved else "rejected"), final
    assert final["output"] == ("one two" if approved else ""), final
    assert final["id"] == run_id and final["thread_id"] == run["thread_id"], final
    assert api.get(path).raise_for_status().json() == final
    assert api.post(f"{path}/resume", json={"approved": approved}).status_code == 409

    remote = aegra.get(f"{upstream}/runs").raise_for_status().json()
    remote_ids = {entry["run_id"] for entry in remote}
    assert len(remote_ids) == 2 and run_id not in remote_ids, remote
    assert {entry["status"] for entry in remote} == {"interrupted", "success"}, remote
    print(
        f"{run_id} {final['status']}: SSE cursor {cursor} -> {final['revision']}; two Aegra runs"
    )


def chat(api):
    run = api.post(
        "/runs", json={"kind": "chat", "prompt": "Count words in one two three"}
    )
    run = run.raise_for_status().json()
    with api.stream("GET", f"/runs/{run['id']}/events") as response:
        events = list(snapshots(response))
    final = events[-1]
    assert final["status"] == "completed" and final["tools"] == ["count_words"], final
    assert final["output"] == "Word count: 3.", final
    assert any(event["status"] == "running" and event["output"] for event in events), (
        events
    )
    print(f"{run['id']} chat: streamed text and count_words tool verified")


def cancel(api):
    run = api.post("/runs", json={"kind": "pipeline", "prompt": "cancel this"})
    run_id = run.raise_for_status().json()["id"]
    path = f"/runs/{run_id}"
    cancelled = api.post(f"{path}/cancel").raise_for_status().json()
    assert cancelled["status"] == "cancelled", cancelled
    with api.stream("GET", f"{path}/events") as response:
        assert list(snapshots(response))[-1]["status"] == "cancelled"
    assert api.post(f"{path}/resume", json={"approved": True}).status_code == 409
    print(f"{run_id} cancelled: SSE terminal snapshot verified")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="agent-aegra")
    parser.add_argument("--api")
    parser.add_argument("--aegra")
    args = parser.parse_args()
    compose = aegra_compose(args.project)
    api_url = args.api or published_url(compose, "api", 8000)
    aegra_url = args.aegra or published_url(compose, "aegra", 2026)
    with (
        httpx.Client(base_url=api_url, timeout=20) as api,
        httpx.Client(base_url=aegra_url, timeout=20) as aegra,
    ):
        api.get("/health").raise_for_status()
        assert aegra.get("/health").raise_for_status().json()["status"] == "healthy"
        pipeline(api, aegra, approved=True)
        pipeline(api, aegra, approved=False)
        chat(api)
        cancel(api)


if __name__ == "__main__":
    main()
