"""Stop FastAPI before Aegra dispatch and during an active Aegra run."""

import argparse
import subprocess
import time
from contextlib import ExitStack, contextmanager
from uuid import UUID

import httpx

from scripts.check_aegra import snapshots
from scripts.check_aegra_failover import pause, verify_finished
from scripts.compose_lab import aegra_compose, published_url


def psql(compose):
    return [
        *compose,
        "exec",
        "-T",
        "postgres",
        "psql",
        "-XqAt",
        "-U",
        "aegra",
        "-d",
        "aegra",
        "-v",
        "ON_ERROR_STOP=1",
    ]


@contextmanager
def lock_writes(compose, table):
    with subprocess.Popen(
        psql(compose), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as process:
        process.stdin.write(
            f"BEGIN; SET LOCAL statement_timeout = '8s'; LOCK TABLE {table} IN SHARE MODE;\n"
        )
        process.stdin.write("\\echo locked\n")
        process.stdin.flush()
        assert process.stdout.readline().strip() == "locked", f"Could not lock {table}"
        try:
            yield
        finally:
            process.communicate("ROLLBACK;\n", timeout=10)
            assert process.returncode == 0


def linked_run(compose, run_id):
    query = f"SELECT remote_run_id FROM workbench.runs WHERE id = '{UUID(run_id)}'"
    return subprocess.check_output(
        [*psql(compose), "-c", query], text=True, timeout=10
    ).strip()


def wait_until_running(aegra, compose, waiting):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        if remote_id := linked_run(compose, waiting["id"]):
            remote = (
                aegra.get(f"/threads/{waiting['thread_id']}/runs/{remote_id}")
                .raise_for_status()
                .json()
            )
            if remote["status"] == "running":
                return remote_id
        time.sleep(0.1)
    raise AssertionError("Aegra did not start and link the resumed run")


def wait_for_accepted(aegra, waiting):
    end = time.monotonic() + 12
    while time.monotonic() < end:
        runs = (
            aegra.get(f"/threads/{waiting['thread_id']}/runs").raise_for_status().json()
        )
        for run in runs:
            if (
                run["config"].get("configurable", {}).get("workbench_operation_id")
                and run["status"] != "interrupted"
            ):
                return run["run_id"]
        time.sleep(0.1)
    raise AssertionError("Aegra did not accept the resumed run")


def recover_unlinked(api, replica, aegra, compose):
    path, waiting = pause(api)
    cursor = waiting["revision"]
    try:
        with ExitStack() as local_lock:
            with lock_writes(compose, "public.runs"):
                api.post(f"{path}/resume", json={"approved": True}).raise_for_status()
                local_lock.enter_context(lock_writes(compose, "workbench.runs"))
            remote_id = wait_for_accepted(aegra, waiting)
            assert not linked_run(compose, waiting["id"])
            subprocess.run([*compose, "stop", "--timeout", "0", "api"], check=True)
        with replica.stream(
            "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
        ) as stream:
            final = list(snapshots(stream, after=cursor))[-1]
        verify_finished(aegra, path, waiting, final, replica)
        assert linked_run(compose, waiting["id"]) == remote_id
        print(
            f"Stopped primary before saving the Aegra ID: {final['id']} recovered existing run {remote_id}"
        )
    finally:
        subprocess.run([*compose, "start", "--wait", "api"], check=True)


def recover(api, replica, aegra, compose, *, active):
    path, waiting = pause(api)
    cursor = waiting["revision"]
    table = "public.checkpoints" if active else "public.runs"
    try:
        with lock_writes(compose, table):
            api.post(f"{path}/resume", json={"approved": True}).raise_for_status()
            if active:
                remote_id = wait_until_running(aegra, compose, waiting)
            else:
                assert not linked_run(compose, waiting["id"])
            subprocess.run([*compose, "stop", "--timeout", "0", "api"], check=True)
            assert replica.get(path).raise_for_status().json()["status"] == "running"
        with replica.stream(
            "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
        ) as stream:
            final = list(snapshots(stream, after=cursor))[-1]
        verify_finished(aegra, path, waiting, final, replica)
        if active:
            assert linked_run(compose, waiting["id"]) == remote_id
        stage = "Aegra running" if active else "before Aegra accepted the dispatch"
        print(
            f"Stopped primary {stage}: {final['id']} completed on replica, one Aegra resume"
        )
    finally:
        subprocess.run([*compose, "start", "--wait", "api"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", default="agent-aegra")
    args = parser.parse_args()
    compose = aegra_compose(args.project)
    with (
        httpx.Client(base_url=published_url(compose, "api", 8000), timeout=25) as api,
        httpx.Client(
            base_url=published_url(compose, "api-replica", 8000), timeout=25
        ) as replica,
        httpx.Client(
            base_url=published_url(compose, "aegra", 2026), timeout=25
        ) as aegra,
    ):
        recover(api, replica, aegra, compose, active=False)
        recover_unlinked(api, replica, aegra, compose)
        recover(api, replica, aegra, compose, active=True)


if __name__ == "__main__":
    main()
