"""Inject Pod failures only into the dedicated local agent kind release."""

import argparse
import json
import subprocess
import time
from contextlib import contextmanager
from uuid import UUID

import httpx

from scripts.check_aegra import snapshots
from scripts.check_aegra_failover import pause

KUBE = ["kubectl", "--context", "kind-jyje-agent-lab", "-n", "agent-lab"]
PSQL = [
    *KUBE,
    "exec",
    "-i",
    "agent-postgres-0",
    "--",
    "psql",
    "-XqAt",
    "-U",
    "aegra",
    "-d",
    "aegra",
    "-v",
    "ON_ERROR_STOP=1",
]


def kubectl(*args: str) -> str:
    return subprocess.check_output([*KUBE, *args], text=True, timeout=90).strip()


def sql(query: str) -> str:
    return subprocess.check_output([*PSQL, "-c", query], text=True, timeout=10).strip()


def pods(component: str) -> dict[str, str]:
    selector = (
        f"app.kubernetes.io/instance=agent,app.kubernetes.io/component={component}"
    )
    items = json.loads(kubectl("get", "pods", "-l", selector, "-o", "json"))["items"]
    ready = {
        item["metadata"]["name"]: item["status"]["podIP"]
        for item in items
        if not item["metadata"].get("deletionTimestamp")
        and any(
            c["type"] == "Ready" and c["status"] == "True"
            for c in item["status"].get("conditions", [])
        )
    }
    assert len(ready) == 2, ready
    return ready


@contextmanager
def forward(pod: str, *, kube=KUBE):
    with subprocess.Popen(
        [*kube, "port-forward", "--address=127.0.0.1", f"pod/{pod}", ":8000"],
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            assert process.stdout
            line = process.stdout.readline()
            assert line.startswith("Forwarding from 127.0.0.1:"), line
            base = line.split()[2]
            with httpx.Client(
                base_url=f"http://{base}", timeout=30, trust_env=False
            ) as client:
                mode = client.get("/providers/default").raise_for_status().json()
                assert mode["recovery_enabled"] and mode["execution_mode"] == "remote"
                yield client
        finally:
            process.terminate()


@contextmanager
def hold_checkpoint():
    # Keep the tiny FakeLLM workflow in flight until the actual worker is known.
    with subprocess.Popen(
        PSQL, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as process:
        assert process.stdin and process.stdout
        process.stdin.write(
            "BEGIN; SET LOCAL statement_timeout='8s'; "
            "SET LOCAL idle_in_transaction_session_timeout='50s'; "
            "LOCK TABLE public.checkpoints IN SHARE MODE; SELECT 'locked';\n"
        )
        process.stdin.flush()
        try:
            assert process.stdout.readline().strip() == "locked"
            yield
        finally:
            process.communicate("ROLLBACK;\n", timeout=8)
            assert process.returncode == 0


def owners(run_id: UUID, api: str, ip: str, workers: dict[str, str]) -> tuple[str, str]:
    # PostgreSQL splits the bigint advisory lock key into two 32-bit fields.
    query = f"""
        SELECT host(a.client_addr), r.claimed_by, r.run_id
        FROM workbench.runs w JOIN public.runs r ON r.run_id::text = w.remote_run_id
        JOIN pg_locks l ON l.locktype='advisory' AND l.granted AND l.objsubid=1
          AND l.classid::bigint = (hashtextextended(w.id::text,27) >> 32 & 4294967295)
          AND l.objid::bigint = (hashtextextended(w.id::text,27) & 4294967295)
        JOIN pg_stat_activity a ON a.pid=l.pid
        WHERE w.id='{run_id}' AND r.status='running' AND r.claimed_by IS NOT NULL
    """
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        row = sql(query)
        if row:
            address, owner, remote_id = row.split("|")
            assert address == ip, (api, ip, address)
            (worker,) = [name for name in workers if owner.startswith(name + "-")]
            return worker, str(UUID(remote_id))
        time.sleep(0.1)
    raise TimeoutError(f"No active claim found for {run_id}")


def interrupt(pod: str) -> None:
    print(f"Stopping {pod}", flush=True)
    # Wait for kubelet to stop the container. A force-delete can remove the
    # object while the old worker is still executing behind the checkpoint lock.
    kubectl("delete", "pod", pod, "--grace-period=1", "--wait=true", "--timeout=15s")


def replay(client: httpx.Client, path: str, cursor: int, expected: str) -> dict:
    with client.stream(
        "GET", path + "/events", headers={"Last-Event-ID": str(cursor)}
    ) as response:
        events = list(snapshots(response, after=cursor, deadline=time.monotonic() + 95))
    final = events[-1]
    assert final["status"] == expected, final
    assert all(e["status"] == "running" for e in events[:-1]), events
    assert [e["revision"] for e in events] == list(
        range(cursor + 1, final["revision"] + 1)
    )
    assert client.get(path).raise_for_status().json() == final
    return final


def verify_upstream(thread: UUID, remote_id: str, expected: str) -> int:
    query = f"""
        SELECT run_id,status,coalesce(execution_params->>'_retry_count','0')
        FROM public.runs WHERE thread_id::text='{thread}'
    """
    rows = [row.split("|") for row in sql(query).splitlines()]
    assert len(rows) == 2, rows
    (resumed,) = [row for row in rows if row[0] == remote_id]
    assert resumed[1] == expected, rows
    assert all(row[1] == "interrupted" for row in rows if row != resumed)
    return int(resumed[2])


def exercise(case: str) -> None:
    for component in ("api", "aegra"):
        kubectl("rollout", "status", f"deployment/agent-{component}", "--timeout=75s")
    replicas = pods("api")
    first, second = replicas
    workers = pods("aegra")
    with forward(first) as primary, forward(second) as peer:
        if case == "waiting-worker":
            with hold_checkpoint():
                created = (
                    primary.post(
                        "/runs", json={"kind": "pipeline", "prompt": "shared   draft"}
                    )
                    .raise_for_status()
                    .json()
                )
                initial_worker, _ = owners(
                    UUID(created["id"]), first, replicas[first], workers
                )
            path = f"/runs/{created['id']}"
            with primary.stream("GET", path + "/events") as response:
                waiting = next(
                    e for e in snapshots(response) if e["status"] != "running"
                )
            assert (
                waiting["status"] == "waiting" and waiting["approval"] == "shared draft"
            )
            interrupt(initial_worker)
            kubectl("rollout", "status", "deployment/agent-aegra", "--timeout=75s")
            workers = pods("aegra")
            assert initial_worker not in workers
        else:
            path, waiting = pause(primary)
        run_id = UUID(waiting["id"])
        cursor = waiting["revision"]
        print(f"{case} {run_id} waiting at {cursor}", flush=True)
        assert peer.get(path).raise_for_status().json() == waiting
        if case == "waiting":
            interrupt(first)
            assert peer.get(path).raise_for_status().json() == waiting
            primary = peer
            first = second
        cancel = case.endswith("cancel")
        with hold_checkpoint():
            primary.post(path + "/resume", json={"approved": True}).raise_for_status()
            assert (
                peer.post(path + "/resume", json={"approved": True}).status_code == 409
            )
            worker, remote_id = owners(run_id, first, replicas[first], workers)
            print(f"Claims: {first}, {worker}, upstream {remote_id}", flush=True)
            if not case.startswith("waiting"):
                interrupt(first if case.startswith("api") else worker)
            started = time.monotonic()
            if case.startswith("api"):
                _, reclaimed_id = owners(run_id, second, replicas[second], workers)
                assert reclaimed_id == remote_id
            if cancel:
                result = peer.post(path + "/cancel")
                assert result.status_code in (200, 503), result.text
                if result.status_code == 503:
                    assert result.headers.get("Retry-After") == "1"
                else:
                    assert result.json()["status"] == "cancelled"
        final = replay(peer, path, cursor, "cancelled" if cancel else "completed")
        elapsed = time.monotonic() - started
        if cancel:
            assert peer.post(path + "/cancel").raise_for_status().json() == final
        else:
            assert final["output"] == "shared draft"
        assert peer.post(path + "/resume", json={"approved": True}).status_code == 409
        retries = verify_upstream(
            UUID(waiting["thread_id"]),
            remote_id,
            "interrupted" if cancel else "success",
        )
        if case == "worker":
            assert retries > 0, "The interrupted worker's lease was not reclaimed"
        print(
            f"PASS {case}: {final['status']}, SSE {cursor} -> {final['revision']}, retries {retries}, {elapsed:.2f}s",
            flush=True,
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cases = [
        "waiting",
        "waiting-worker",
        "api",
        "worker",
        "api-cancel",
        "worker-cancel",
    ]
    parser.add_argument("--case", choices=cases, action="append")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    if kubectl("get", "nodes", "-o", "name") != "node/jyje-agent-lab-control-plane":
        raise SystemExit("Use the dedicated single-node kind cluster")
    for case in args.case or cases:
        exercise(case)
    for component in ("api", "aegra"):
        kubectl("rollout", "status", f"deployment/agent-{component}", "--timeout=75s")
        print(component, "ready:", *pods(component))


if __name__ == "__main__":
    main()
