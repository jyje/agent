"""Interrupt Aegra and Redis independently in the local Aegra Compose lab."""

import argparse
import subprocess
import time
from uuid import UUID

import httpx

from scripts.check_aegra import snapshots
from scripts.check_aegra_failover import pause, verify_finished
from scripts.check_aegra_recovery import (
    linked_run,
    lock_writes,
    psql,
    wait_until_running,
)
from scripts.compose_lab import aegra_compose, published_url


def stop(compose, service):
    subprocess.run([*compose, "stop", "--timeout", "0", service], check=True)


def start(compose, service):
    subprocess.run([*compose, "start", "--wait", service], check=True)


def checkpoint_id(aegra, waiting):
    state = (
        aegra.get(f"/threads/{waiting['thread_id']}/state").raise_for_status().json()
    )
    assert state["next"] == ["review"], state
    return state["checkpoint_id"]


def finish(api, aegra, path, waiting, *, timeout=100):
    cursor = waiting["revision"]
    with api.stream(
        "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
    ) as stream:
        final = list(
            snapshots(stream, after=cursor, deadline=time.monotonic() + timeout)
        )[-1]
    verify_finished(aegra, path, waiting, final, api)
    return final["revision"]


def waiting_case(api, aegra, compose, service):
    path, waiting = pause(api)
    checkpoint = checkpoint_id(aegra, waiting)
    try:
        stop(compose, service)
        if service != "postgres":
            assert api.get(path).raise_for_status().json() == waiting
    finally:
        start(compose, service)
    assert checkpoint_id(aegra, waiting) == checkpoint
    assert api.get(path).raise_for_status().json() == waiting
    api.post(f"{path}/resume", json={"approved": True}).raise_for_status()
    revision = finish(api, aegra, path, waiting)
    print(
        f"{service} / waiting: same checkpoint, SSE {waiting['revision']} -> {revision}, one resume",
        flush=True,
    )


def active_case(api, aegra, compose, service):
    path, waiting = pause(api)
    try:
        with lock_writes(compose, "public.checkpoints"):
            api.post(f"{path}/resume", json={"approved": True}).raise_for_status()
            remote_id = wait_until_running(aegra, compose, waiting)
            assert api.get(path).raise_for_status().json()["status"] == "running"
            stop(compose, service)
        # Let the active worker observe a Redis outage before Redis comes back.
        if service == "redis":
            time.sleep(2)
    finally:
        started = time.monotonic()
        start(compose, service)
    revision = finish(api, aegra, path, waiting)
    assert linked_run(compose, waiting["id"]) == remote_id
    query = f"SELECT coalesce(execution_params->>'_retry_count', '0') FROM public.runs WHERE run_id = '{UUID(remote_id)}'"
    retries = int(
        subprocess.check_output([*psql(compose), "-c", query], text=True, timeout=10)
    )
    if service == "aegra":
        assert retries > 0, "Aegra did not reclaim the killed worker's lease"
    print(
        f"{service} / running: same Aegra run, SSE {waiting['revision']} -> {revision}, "
        f"worker retries {retries}, {time.monotonic() - started:.1f}s after restart command",
        flush=True,
    )


def dispatch_case(api, aegra, compose, service):
    path, waiting = pause(api)
    try:
        stop(compose, service)
        assert api.post(f"{path}/resume", json={"approved": True}).status_code == 202
        assert api.post(f"{path}/resume", json={"approved": True}).status_code == 409
        if service == "redis":
            deadline = time.monotonic() + 12
            while time.monotonic() < deadline:
                runs = (
                    aegra.get(f"/threads/{waiting['thread_id']}/runs")
                    .raise_for_status()
                    .json()
                )
                if sorted(run["status"] for run in runs) == ["interrupted", "pending"]:
                    print(
                        "The Redis outage left one durable Aegra run pending",
                        flush=True,
                    )
                    break
                time.sleep(0.2)
            else:
                raise AssertionError(
                    "Aegra did not persist the pending run during the Redis outage"
                )
        else:
            assert not linked_run(compose, waiting["id"])
    finally:
        start(compose, service)
    revision = finish(api, aegra, path, waiting, timeout=170)
    print(
        f"{service} / dispatch: one approval, SSE {waiting['revision']} -> {revision}",
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="agent-aegra")
    parser.add_argument(
        "--service", choices=("aegra", "redis", "postgres"), action="append"
    )
    parser.add_argument(
        "--phase", choices=("waiting", "running", "dispatch"), action="append"
    )
    args = parser.parse_args()
    if "postgres" in (args.service or ()) and set(args.phase or ()) - {"waiting"}:
        parser.error("PostgreSQL restart verification covers approval checkpoints")
    compose = aegra_compose(args.project)
    cases = {"waiting": waiting_case, "running": active_case, "dispatch": dispatch_case}
    with (
        httpx.Client(base_url=published_url(compose, "api", 8000), timeout=25) as api,
        httpx.Client(
            base_url=published_url(compose, "aegra", 2026), timeout=10
        ) as aegra,
    ):
        for service in args.service or ("aegra", "redis"):
            phases = ("waiting",) if service == "postgres" else ("waiting", "running")
            for phase in args.phase or phases:
                cases[phase](api, aegra, compose, service)


if __name__ == "__main__":
    main()
