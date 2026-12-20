"""Check a saved Codex or Copilot device login with live inference.

Start the local API on 127.0.0.1:8000 and sign in once under Settings first.
This makes a few short requests on that subscription. Credentials stay in the API process.
The sessions created here are deleted at the end unless --keep is set.
"""

import argparse
import json
import time

import httpx

API = "http://127.0.0.1:8000"
ENDED = {"completed", "failed", "rejected", "cancelled"}


def connect(api: httpx.Client, provider: str) -> tuple[str, dict[str, str]]:
    """Reopen the saved login the way Settings does, then read its model list."""
    saved = api.post(f"/providers/{provider}/device", params={"restore": True}).raise_for_status().json()
    if not saved["available"]:
        raise SystemExit(f"No saved {provider} login. Sign in under Settings first.")
    for _ in range(60):
        response = api.post("/providers/device/status", headers={"X-Agent-Key": saved["handle"]})
        if response.is_error:
            raise SystemExit(response.json()["detail"])
        if models := response.json():
            return saved["handle"], models
        time.sleep(1)
    raise TimeoutError("The model list did not arrive")


def follow(api: httpx.Client, run_id: str, until: set[str]) -> tuple[dict, float | None]:
    """Return the first snapshot in one of the given states and the time to first text."""
    start, first = time.monotonic(), None
    with api.stream("GET", f"/runs/{run_id}/events") as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data: "):
                continue
            snapshot = json.loads(line[6:])
            if first is None and snapshot["output"]:
                first = time.monotonic() - start
            if snapshot["status"] in until:
                return snapshot, first
    raise AssertionError(f"The event stream ended before {until}")


def spans(api: httpx.Client, run: dict) -> list[dict]:
    trace = api.get(f"/runs/{run['id']}/observability").raise_for_status().json()
    return trace["spans"]


def verify(api: httpx.Client, sessions: list[str]) -> None:
    def ask(prompt: str, until: set[str], thread: str | None = None):
        start = time.monotonic()
        body = {"kind": "chat", "prompt": prompt, "thread_id": thread}
        run = api.post("/runs", json=body).raise_for_status().json()
        if run["thread_id"] not in sessions:
            sessions.append(run["thread_id"])
        result, first = follow(api, run["id"], until)
        timing = f"first text {first:.1f}s, " if first is not None else ""
        return result, f"{timing}total {time.monotonic() - start:.1f}s"

    run, timing = ask("Use the count_words tool on this text: alpha beta gamma delta", ENDED)
    assert run["status"] == "completed", run["error"]
    assert "4" in run["output"] or "four" in run["output"].lower(), run["output"]
    recorded = spans(api, run)
    assert any(span["name"] == "tool.count_words" for span in recorded), [s["name"] for s in recorded]
    print(f"PASS chat and tool call ({timing})", flush=True)

    follow_up, timing = ask(
        "Which text did I give you? Reply with that text only.", ENDED, run["thread_id"]
    )
    assert "alpha beta gamma delta" in follow_up["output"].lower(), follow_up["output"]
    print(f"PASS follow-up in the same session ({timing})", flush=True)

    plan, timing = ask(
        "Plan and run an AI review: The release notes are ready for a final check.",
        ENDED | {"waiting"},
    )
    assert plan["status"] == "waiting", (plan["status"], plan["error"], plan["output"])
    print(f"PASS workflow plan waits for approval ({timing})", flush=True)
    start = time.monotonic()
    api.post(f"/runs/{plan['id']}/resume", json={"approved": True}).raise_for_status()
    done, _ = follow(api, plan["id"], ENDED)
    assert done["status"] == "completed", done["error"]
    assert set(done["workflow_nodes"].values()) == {"done"}, done["workflow_nodes"]
    print(f"PASS approved workflow ran every task ({time.monotonic() - start:.1f}s)", flush=True)

    generations = [span for item in (run, follow_up, done) for span in spans(api, item)
                   if span["name"].startswith("model.")]
    print(f"model spans: {len(generations)}, example: {json.dumps(generations[0])[:600]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["codex", "copilot"])
    parser.add_argument("--model", help="Omit to list the models this login can use")
    parser.add_argument("--keep", action="store_true", help="Keep the sessions created by the check")
    args = parser.parse_args()
    headers = {"Origin": "http://localhost:1420", "X-Agent-Local": "1"}
    with httpx.Client(base_url=API, headers=headers, timeout=180, trust_env=False) as api:
        handle, models = connect(api, args.provider)
        api.headers["X-Agent-Key"] = handle
        sessions: list[str] = []
        try:
            print(f"PASS restored login, {len(models)} models")
            if not args.model:
                print("\n".join(models))
                return
            if args.model not in models:
                raise SystemExit(f"This login cannot use {args.model}")
            api.headers.update({"X-Agent-Provider": args.provider, "X-Agent-Model": args.model})
            verify(api, sessions)
        finally:
            if not args.keep:
                for session in sessions:
                    api.delete(f"/sessions/{session}")
            api.post("/providers/device/disconnect")


if __name__ == "__main__":
    main()
