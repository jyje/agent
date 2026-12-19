"""Guard against false positives in the kind failure checks."""

import json
from uuid import uuid4

import httpx
import pytest

from scripts import check_kind_recovery as lab


def test_recovery_requires_original_remote_id_and_one_resume(monkeypatch):
    thread, resume = uuid4(), str(uuid4())
    rows = [f"{uuid4()}|interrupted|0", f"{resume}|success|1"]
    monkeypatch.setattr(lab, "sql", lambda query: "\n".join(rows))
    assert lab.verify_upstream(thread, resume, "success") == 1
    with pytest.raises(AssertionError):
        lab.verify_upstream(thread, resume, "interrupted")
    rows.append(f"{uuid4()}|success|0")
    with pytest.raises(AssertionError):
        lab.verify_upstream(thread, resume, "success")


@pytest.mark.parametrize("revisions", [[7, 8, 9], [7, 9], [7, 8, 8, 9]])
def test_replay_requires_contiguous_revisions(revisions):
    final = {"revision": 9, "status": "completed"}

    def reply(request: httpx.Request) -> httpx.Response:
        if not request.url.path.endswith("/events"):
            return httpx.Response(200, json=final)
        assert request.headers["Last-Event-ID"] == "6"
        lines = []
        for revision in revisions:
            row = (
                final if revision == 9 else {"revision": revision, "status": "running"}
            )
            lines.append(f"id: {revision}\ndata: {json.dumps(row)}\n\n")
        return httpx.Response(
            200, text="".join(lines), headers={"Content-Type": "text/event-stream"}
        )

    with httpx.Client(
        base_url="http://test", transport=httpx.MockTransport(reply)
    ) as client:
        if revisions == [7, 8, 9]:
            assert lab.replay(client, "/runs/demo", 6, "completed") == final
        else:
            with pytest.raises(AssertionError):
                lab.replay(client, "/runs/demo", 6, "completed")
