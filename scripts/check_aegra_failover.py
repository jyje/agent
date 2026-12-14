"""Check paused-run recovery across FastAPI processes in the Aegra Compose lab."""

import argparse
import subprocess
from concurrent.futures import ThreadPoolExecutor

import httpx

from scripts.check_aegra import snapshots
from scripts.compose_lab import aegra_compose, published_url


def pause(api):
    created = api.post("/runs", json={"kind": "pipeline", "prompt": "shared   draft"})
    path = f"/runs/{created.raise_for_status().json()['id']}"
    with api.stream("GET", f"{path}/events") as response:
        waiting = next(
            item for item in snapshots(response) if item["status"] != "running"
        )
    assert waiting["status"] == "waiting" and waiting["approval"] == "shared draft", (
        waiting
    )
    return path, waiting


def verify_finished(aegra, path, waiting, final, *apis):
    assert final["status"] == "completed" and final["output"] == "shared draft", final
    assert (
        final["id"] == waiting["id"] and final["thread_id"] == waiting["thread_id"]
    ), final
    for api in apis:
        assert api.get(path).raise_for_status().json() == final
        assert api.post(f"{path}/resume", json={"approved": True}).status_code == 409
        cursor = waiting["revision"]
        with api.stream(
            "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
        ) as stream:
            replayed = list(snapshots(stream, after=cursor))
        assert replayed[-1] == final
        assert [item["revision"] for item in replayed] == list(
            range(cursor + 1, final["revision"] + 1)
        )
    upstream = f"/threads/{waiting['thread_id']}/runs"
    remote = aegra.get(upstream).raise_for_status().json()
    assert sorted(run["status"] for run in remote) == ["interrupted", "success"], remote


def check_restart(api, aegra, compose):
    path, waiting = pause(api)
    cursor = waiting["revision"]
    subprocess.run([*compose, "restart", "--timeout", "0", "api"], check=True)
    subprocess.run([*compose, "start", "--wait", "api"], check=True)
    assert api.get(path).raise_for_status().json() == waiting
    with api.stream(
        "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
    ) as stream:
        api.post(f"{path}/resume", json={"approved": True}).raise_for_status()
        final = list(snapshots(stream, after=cursor))[-1]
    verify_finished(aegra, path, waiting, final, api)
    print(f"Restart: {final['id']} resumed, SSE {cursor} -> {final['revision']}")


def check_replica(api, replica, aegra, compose):
    path, waiting = pause(api)
    cursor = waiting["revision"]
    headers = {"Last-Event-ID": str(cursor)}
    subprocess.run([*compose, "stop", "--timeout", "0", "api"], check=True)
    try:
        assert replica.get(path).raise_for_status().json() == waiting
        with replica.stream("GET", f"{path}/events", headers=headers) as replica_stream:
            replica.post(f"{path}/resume", json={"approved": True}).raise_for_status()
            final = list(snapshots(replica_stream, after=cursor))[-1]
    finally:
        subprocess.run([*compose, "start", "--wait", "api"], check=True)
    verify_finished(aegra, path, waiting, final, api, replica)
    print(
        f"Replica: {final['id']} approved with primary stopped, both APIs replayed SSE through {final['revision']}"
    )


def check_concurrent_approval(api, replica, aegra):
    path, waiting = pause(api)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(client.post, f"{path}/resume", json={"approved": True})
            for client in (api, replica)
        ]
        statuses = sorted(future.result().status_code for future in futures)
    assert statuses == [202, 409], statuses
    cursor = waiting["revision"]
    with replica.stream(
        "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
    ) as stream:
        final = list(snapshots(stream, after=cursor))[-1]
    verify_finished(aegra, path, waiting, final, api, replica)
    print(
        f"Concurrent approval: {final['id']} returned HTTP 202 and 409, one Aegra resume"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="agent-aegra")
    args = parser.parse_args()
    compose = aegra_compose(args.project)
    with (
        httpx.Client(base_url=published_url(compose, "api", 8000), timeout=20) as api,
        httpx.Client(
            base_url=published_url(compose, "api-replica", 8000), timeout=20
        ) as replica,
        httpx.Client(
            base_url=published_url(compose, "aegra", 2026), timeout=20
        ) as aegra,
    ):
        for client in (api, replica, aegra):
            client.get("/health").raise_for_status()
        check_restart(api, aegra, compose)
        check_replica(api, replica, aegra, compose)
        check_concurrent_approval(api, replica, aegra)


if __name__ == "__main__":
    main()
