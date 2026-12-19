"""Verify authenticated cancellation on two replicas in the isolated Compose lab."""

import argparse
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from uuid import UUID

import httpx

from scripts.check_aegra import snapshots
from scripts.check_aegra_failover import pause
from scripts.check_aegra_recovery import lock_writes, psql, wait_until_running
from scripts.compose_lab import ROOT, aegra_compose, published_url


def check_access(api: httpx.Client, replica: httpx.Client) -> None:
    path, waiting = pause(api)
    session = f"/sessions/{waiting['thread_id']}"
    with httpx.Client(base_url=replica.base_url, trust_env=False) as other:
        for auth in ("", "Bearer invalid"):
            assert (
                other.post(
                    path + "/cancel", headers={"Authorization": auth}
                ).status_code
                == 401
            )
        other.headers["Authorization"] = "Bearer lab-bob"
        for method, url, body in [
            ("GET", path, None),
            ("GET", path + "/events", None),
            ("GET", path + "/observability", None),
            ("POST", path + "/cancel", None),
            ("POST", path + "/resume", {"approved": True}),
            ("POST", path + "/feedback", {"value": 1}),
            ("GET", session, None),
            ("PATCH", session, {"title": "other"}),
            ("POST", session + "/fork", {}),
            ("DELETE", session, None),
        ]:
            response = other.request(method, url, json=body)
            assert response.status_code == 404, (url, response.status_code)
        for url in ("/sessions", "/observability"):
            assert waiting["id"] not in other.get(url).raise_for_status().text

    # A login cookie issued by one API must work on the other and be revoked on both.
    with httpx.Client(trust_env=False) as browser:
        browser.post(
            api.base_url.join("/auth/session"), json={"token": "lab-alice"}
        ).raise_for_status()
        cookie = browser.cookies["agent_session"]
        assert (
            browser.get(replica.base_url.join(path)).raise_for_status().json()
            == waiting
        )
        browser.post(replica.base_url.join("/auth/logout")).raise_for_status()
        assert (
            browser.get(
                api.base_url.join(path), headers={"Cookie": f"agent_session={cookie}"}
            ).status_code
            == 401
        )
    cancelled = replica.post(path + "/cancel").raise_for_status().json()
    assert cancelled["status"] == "cancelled" and cancelled["approval"] is None
    assert api.post(path + "/resume", json={"approved": True}).status_code == 409
    print("Access checks passed, including cookie revocation and waiting cancellation.")


def submit(api: httpx.Client) -> str:
    response = api.post("/runs", json={"kind": "pipeline", "prompt": "replica   test"})
    return str(UUID(response.raise_for_status().json()["id"]))


def wait_for_requests(compose: list[str], ids: list[str]) -> None:
    values = ",".join(f"'{UUID(rid)}'" for rid in ids)
    query = f"""SELECT count(*) FROM workbench.runs WHERE id IN ({values})
                AND (cancel_requested OR snapshot->>'status' = 'cancelled')"""
    deadline = time.monotonic() + 3
    while True:
        count = subprocess.check_output(
            [*psql(compose), "-c", query], text=True, timeout=3
        )
        if int(count) == len(ids):
            return
        assert time.monotonic() < deadline, count
        time.sleep(0.05)


def check_handoff(
    api: httpx.Client, replica: httpx.Client, aegra: httpx.Client, compose: list[str]
) -> None:
    """Stop the paused claim holder after the replica records a cancellation."""
    path, waiting = pause(api)
    try:
        with (
            ThreadPoolExecutor(max_workers=1) as pool,
            lock_writes(compose, "public.checkpoints"),
        ):
            api.post(path + "/resume", json={"approved": True}).raise_for_status()
            remote_id = wait_until_running(aegra, compose, waiting)
            subprocess.run([*compose, "pause", "api"], check=True, timeout=5)
            pending = pool.submit(replica.post, path + "/cancel")
            wait_for_requests(compose, [waiting["id"]])
            subprocess.run(
                [*compose, "stop", "--timeout", "0", "api"], check=True, timeout=5
            )
            final = pending.result(timeout=5).raise_for_status().json()
            assert final["status"] == "cancelled", final
    finally:
        subprocess.run([*compose, "unpause", "api"], check=False, timeout=5)
        subprocess.run([*compose, "start", "--wait", "api"], check=True, timeout=60)
    # Docker can assign a new ephemeral port after restarting the container.
    api.base_url = httpx.URL(published_url(compose, "api", 8000))
    assert api.post(path + "/cancel").raise_for_status().json() == final
    cursor = waiting["revision"]
    with api.stream(
        "GET", path + "/events", headers={"Last-Event-ID": str(cursor)}
    ) as response:
        assert list(snapshots(response, after=cursor))[-1] == final
    remote = (
        aegra.get(f"/threads/{waiting['thread_id']}/runs").raise_for_status().json()
    )
    assert len(remote) == 2 and remote_id in {r["run_id"] for r in remote}
    assert all(r["status"] == "interrupted" for r in remote), remote
    print("Cancellation survived loss of the executing API without redispatch.")


def check_load(
    apis: list[httpx.Client], aegra: httpx.Client, compose: list[str]
) -> None:
    # Fill both four-operation dispatchers before submitting queued work.
    with ThreadPoolExecutor(max_workers=32) as pool:
        with lock_writes(compose, "public.checkpoints"):
            active = list(pool.map(submit, apis * 4))
            deadline = time.monotonic() + 5
            while True:
                states = [aegra.get(f"/threads/{rid}/runs") for rid in active]
                if all(
                    s.is_success and s.json() and s.json()[0]["status"] == "running"
                    for s in states
                ):
                    break
                assert time.monotonic() < deadline, (
                    "Aegra did not start all active runs"
                )
                time.sleep(0.05)
            queued = list(pool.map(submit, apis * 2))
            ids = active + queued
            started = time.monotonic()
            # Exercise both directions and duplicate requests on each operation.
            futures = [
                pool.submit(apis[1 - i % 2].post, f"/runs/{rid}/cancel")
                for i, rid in enumerate(ids * 2)
            ]
            # Hold checkpoints until the cancellation requests reach PostgreSQL.
            wait_for_requests(compose, ids)
            while True:
                states = [
                    aegra.get(f"/threads/{rid}/runs").raise_for_status().json()
                    for rid in active
                ]
                if all(rows[0]["status"] == "interrupted" for rows in states):
                    break
                assert time.monotonic() - started < 4, "Remote interruption timed out"
                time.sleep(0.05)
        results = [f.result().raise_for_status().json() for f in futures]
        elapsed = time.monotonic() - started
    assert results[: len(ids)] == results[len(ids) :]
    for rid, final in zip(ids, results[: len(ids)], strict=True):
        path = f"/runs/{rid}"
        assert final["status"] == "cancelled" and final["id"] == rid, final
        for api in apis:
            assert api.get(path).raise_for_status().json() == final
            with api.stream(
                "GET", path + "/events", headers={"Last-Event-ID": "0"}
            ) as response:
                history = list(snapshots(response, after=0))
            assert [s["revision"] for s in history] == list(
                range(1, final["revision"] + 1)
            )
            assert history[-1] == final and all(
                s["status"] == "running" for s in history[:-1]
            )
        upstream = aegra.get(f"/threads/{rid}/runs")
        if rid in queued:
            assert (
                upstream.status_code == 404 or upstream.raise_for_status().json() == []
            )
        else:
            statuses = [r["status"] for r in upstream.raise_for_status().json()]
            assert statuses == ["interrupted"], (rid, statuses)
    print(
        f"{len(active)} active, {len(queued)} queued, {len(results)} cancellation responses in {elapsed:.2f}s. SSE and Aegra verified."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="agent-cancel-check")
    args = parser.parse_args()
    compose = [
        *aegra_compose(args.project),
        "-f",
        str(ROOT / "compose.replica-test.yml"),
    ]
    headers = {"Authorization": "Bearer lab-alice"}
    with (
        httpx.Client(
            base_url=published_url(compose, "api", 8000),
            headers=headers,
            timeout=20,
            trust_env=False,
        ) as api,
        httpx.Client(
            base_url=published_url(compose, "api-replica", 8000),
            headers=headers,
            timeout=20,
            trust_env=False,
        ) as replica,
        httpx.Client(
            base_url=published_url(compose, "aegra", 2026), trust_env=False
        ) as aegra,
    ):
        for client in (api, replica):
            mode = client.get("/providers/default").raise_for_status().json()
            assert mode["recovery_enabled"] and mode["user"] == "alice", (
                "Use the isolated replica test overlay"
            )
        check_access(api, replica)
        check_load([api, replica], aegra, compose)
        check_handoff(api, replica, aegra, compose)


if __name__ == "__main__":
    main()
