"""Verify the Next.js container and FastAPI through the public Compose URL."""

import argparse
import re
import subprocess

import httpx

from scripts.check_aegra import chat, snapshots
from scripts.compose_lab import ROOT, aegra_compose, published_url


def verify_web(web):
    page = web.get("/").raise_for_status().text
    assert "Agent Orbit" in page
    assets = set(re.findall(r'/(?:_next/static)/[^"\s]+\.(?:js|css)(?=["?])', page))
    assert assets, "No production assets found in the Next.js page"
    for path in assets:
        web.get(path).raise_for_status()
    assert web.get("/api/health").raise_for_status().json() == {"status": "ok"}
    print(
        f"Next.js HTML, {len(assets)} static assets and proxied FastAPI health verified"
    )


def pause_pipeline(api):
    response = api.post(
        "/runs", json={"kind": "pipeline", "prompt": "compose   pipeline"}
    )
    run = response.raise_for_status().json()
    assert response.status_code == 202
    path = f"/runs/{run['id']}"
    with api.stream("GET", f"{path}/events") as stream:
        waiting = next(
            item for item in snapshots(stream) if item["status"] != "running"
        )
    assert (
        waiting["status"] == "waiting" and waiting["approval"] == "compose pipeline"
    ), waiting
    return path, waiting


def approve_pipeline(api, path, waiting):
    cursor = waiting["revision"]
    with api.stream(
        "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
    ) as stream:
        api.post(f"{path}/resume", json={"approved": True}).raise_for_status()
        final = list(snapshots(stream, after=cursor))[-1]
    assert final["status"] == "completed" and final["output"] == "compose pipeline", (
        final
    )
    assert (
        final["id"] == waiting["id"]
        and api.get(path).raise_for_status().json() == final
    )
    assert api.post(f"{path}/resume", json={"approved": True}).status_code == 409
    print(
        f"{final['id']} completed: SSE cursor {cursor} -> {final['revision']} via {api.base_url}"
    )


def verify_restarts(web, api, compose):
    path, waiting = pause_pipeline(api)
    subprocess.run([*compose, "stop", "web"], check=True)
    try:
        try:
            web.get("/", timeout=2)
        except httpx.TransportError:
            pass
        else:
            raise AssertionError("Next.js still responded after its container stopped")
    finally:
        subprocess.run([*compose, "start", "--wait", "web"], check=True)
    assert api.get(path).raise_for_status().json() == waiting
    approve_pipeline(api, path, waiting)
    print("Next.js restart preserved the waiting FastAPI run")

    path, waiting = pause_pipeline(api)
    subprocess.run([*compose, "stop", "api"], check=True)
    try:
        web.get("/").raise_for_status()
        assert api.get("/health").status_code == 502
    finally:
        subprocess.run([*compose, "start", "--wait", "api"], check=True)
    assert api.get("/health").raise_for_status().json() == {"status": "ok"}
    assert api.get(path).raise_for_status().json() == waiting
    approve_pipeline(api, path, waiting)
    print("FastAPI restart preserved and resumed the waiting direct-mode run")


def verify_aegra_restart(web, api, compose):
    path, waiting = pause_pipeline(api)
    with httpx.Client(
        base_url=published_url(compose, "api-replica", 8000), timeout=20
    ) as replica:
        subprocess.run([*compose, "stop", "api"], check=True)
        try:
            web.get("/").raise_for_status()
            assert api.get("/health").status_code == 502
            assert replica.get(path).raise_for_status().json() == waiting
            approve_pipeline(replica, path, waiting)
        finally:
            subprocess.run([*compose, "start", "--wait", "api"], check=True)

    cursor = waiting["revision"]
    with api.stream(
        "GET", f"{path}/events", headers={"Last-Event-ID": str(cursor)}
    ) as stream:
        replayed = list(snapshots(stream, after=cursor))
    assert [entry["revision"] for entry in replayed] == [cursor + 1, cursor + 2]
    assert replayed[-1]["status"] == "completed" and replayed[-1]["id"] == waiting["id"]
    with httpx.Client(
        base_url=published_url(compose, "aegra", 2026), timeout=10
    ) as aegra:
        upstream = (
            aegra.get(f"/threads/{waiting['thread_id']}/runs").raise_for_status().json()
        )
        assert sorted(run["status"] for run in upstream) == [
            "interrupted",
            "success",
        ], upstream
    print(
        "Next.js replayed the completed run after approval through the FastAPI replica"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url")
    parser.add_argument("--project")
    parser.add_argument("--with-aegra", action="store_true")
    parser.add_argument("--check-restarts", action="store_true")
    args = parser.parse_args()
    if args.check_restarts and args.url:
        parser.error(
            "restart checks use the published endpoints of the selected project"
        )
    if args.with_aegra:
        compose = aegra_compose(args.project or "agent-aegra")
    else:
        compose = [
            "docker",
            "compose",
            "-p",
            args.project or "agent-web",
            "-f",
            str(ROOT / "compose.web.yml"),
        ]
    url = (args.url or published_url(compose, "web", 3000)).rstrip("/")
    with (
        httpx.Client(base_url=url, timeout=20) as web,
        httpx.Client(base_url=f"{url}/api", timeout=20) as api,
    ):
        verify_web(web)
        approve_pipeline(api, *pause_pipeline(api))
        chat(api)
        if args.check_restarts:
            check = verify_aegra_restart if args.with_aegra else verify_restarts
            check(web, api, compose)


if __name__ == "__main__":
    main()
