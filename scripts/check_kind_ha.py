"""Exercise datastore failover and the Collector queue on the disposable kind lab."""

import argparse
import base64
import json
import subprocess
import time

import httpx

from scripts.check_aegra import snapshots
from scripts.check_kind_langfuse import (
    observations,
    outage,
    verify,
    web_client,
)
from scripts.check_kind_recovery import forward
from scripts.check_langfuse_gateway import read_pipeline

CONTEXT = ["kubectl", "--context", "kind-jyje-agent-lab"]
KUBE = [*CONTEXT, "-n", "agent-ha"]


def kube(*args: str) -> str:
    return subprocess.check_output([*KUBE, *args], text=True, timeout=120).strip()


def resource(name: str) -> dict:
    return json.loads(kube("get", name, "-o", "json"))


def secret(name: str, data: dict[str, str]) -> None:
    manifest = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name},
        "data": data,
    }
    subprocess.run(
        [*KUBE, "apply", "--server-side", "-f", "-"],
        input=json.dumps(manifest),
        text=True,
        check=True,
    )


def setup() -> None:
    postgres = resource("secret/agent-ha-pg-app")["data"]["uri"]
    redis = base64.b64encode(
        b"redis://redis-writer.agent-ha.svc.cluster.local:6379/0"
    ).decode()
    secret("agent-ha-connections", {"DATABASE_URL": postgres, "REDIS_URL": redis})
    upstream = subprocess.check_output(
        [*CONTEXT, "-n", "agent-lab", "get", "secret/agent-langfuse", "-o", "json"],
        text=True,
        timeout=20,
    )
    secret("agent-langfuse", json.loads(upstream)["data"])


def wait_for(predicate, *, seconds=90):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(0.5)
    raise TimeoutError(predicate.__name__)


def postgres_primary() -> str:
    return resource("cluster/agent-ha-pg")["status"].get("currentPrimary", "")


def redis_primary() -> str:
    response = kube(
        "exec",
        "redis-sentinel-0",
        "--",
        "redis-cli",
        "-p",
        "26379",
        "sentinel",
        "get-master-addr-by-name",
        "primary",
    )
    address = response.splitlines()[0]
    for pod in json.loads(kube("get", "pod", "-l", "app=redis-ha", "-o", "json"))[
        "items"
    ]:
        name = pod["metadata"]["name"]
        if address == pod["status"].get("podIP") or address.split(".")[0] == name:
            return name
    raise RuntimeError(f"Sentinel returned an unknown Redis address: {address}")


def approval(api: httpx.Client, fault) -> None:
    run = (
        api.post("/runs", json={"kind": "pipeline", "prompt": "one   two"})
        .raise_for_status()
        .json()
    )
    path = f"/runs/{run['id']}"
    cursor = ""
    waiting = False
    with api.stream("GET", path + "/events") as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("id: "):
                cursor = line[4:]
            if (
                line.startswith("data: ")
                and json.loads(line[6:])["status"] == "waiting"
            ):
                waiting = True
                break
    assert waiting and cursor
    fault()
    start = time.monotonic()
    api.post(path + "/resume", json={"approved": True}).raise_for_status()
    with api.stream(
        "GET", path + "/events", headers={"Last-Event-ID": cursor}
    ) as response:
        events = list(
            snapshots(response, after=int(cursor), deadline=time.monotonic() + 90)
        )
    assert events and events[-1]["status"] == "completed"
    assert events[-1]["output"] == "one two"
    assert all(item["status"] != "waiting" for item in events)
    print(
        f"PASS approval and SSE replay {run['id']} ({time.monotonic() - start:.2f}s)",
        flush=True,
    )


def postgres_fault() -> None:
    old = postgres_primary()
    assert old
    start = time.monotonic()
    kube("delete", "pod", old, "--grace-period=15", "--wait=false")
    new = wait_for(
        lambda: (current := postgres_primary()) and current != old and current
    )
    kube("wait", f"pod/{new}", "--for=condition=Ready", "--timeout=90s")
    print(
        f"PASS PostgreSQL {old} -> {new} ({time.monotonic() - start:.2f}s)", flush=True
    )


def redis_fault(api: httpx.Client) -> None:
    old = redis_primary()
    assert old.startswith("redis-ha-")
    start = time.monotonic()
    kube("exec", old, "--", "redis-cli", "CLIENT", "PAUSE", "60000", "ALL")
    try:
        new = wait_for(lambda: (current := redis_primary()) != old and current)
        print(
            f"PASS Redis {old} -> {new} ({time.monotonic() - start:.2f}s)", flush=True
        )
        # Push a new broker job while the old writer is still unavailable.
        read_pipeline(api)
    finally:
        kube("exec", old, "--", "redis-cli", "CLIENT", "UNPAUSE")


def durable(api: httpx.Client, outage_seconds: float) -> None:
    pod_names = ("agent-ha-otel-0", "agent-ha-otel-1")
    pvc_names = [f"queue-{pod}" for pod in pod_names]
    original_pvcs = [resource(f"pvc/{name}")["metadata"]["uid"] for name in pvc_names]
    with web_client() as web:
        with outage("langfuse-web", pause=False):
            since = time.monotonic()
            result = read_pipeline(api)
            # Allow the SDK's normal export interval and several Collector retries.
            time.sleep(15)
            kube("delete", "pod", *pod_names, "--wait=true")
            kube("rollout", "status", "sts/agent-ha-otel", "--timeout=90s")
            mounted_pvcs = [
                resource(f"pvc/{name}")["metadata"]["uid"] for name in pvc_names
            ]
            assert mounted_pvcs == original_pvcs
            time.sleep(max(0, outage_seconds - (time.monotonic() - since)))
        verify(web, result, "approval")
        names = [row["name"] for row in observations(web, result["trace_id"])]
        for name in ("POST /runs", "agent.run", "agent.approval"):
            assert names.count(name) == 1, names


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["setup", "postgres", "redis", "otel"])
    parser.add_argument("--outage-seconds", type=float, default=310)
    args = parser.parse_args()
    assert kube("get", "nodes", "-o", "name") == "node/jyje-agent-lab-control-plane"
    if args.case == "setup":
        setup()
        return
    name = kube(
        "get",
        "pod",
        "-l",
        "app.kubernetes.io/instance=agent-ha,app.kubernetes.io/component=api",
        "-o",
        "jsonpath={.items[0].metadata.name}",
    )
    with forward(name, kube=KUBE) as api:
        if args.case == "postgres":
            approval(api, postgres_fault)
        elif args.case == "redis":
            approval(api, lambda: redis_fault(api))
        else:
            durable(api, args.outage_seconds)


if __name__ == "__main__":
    main()
