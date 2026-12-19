"""Exercise the cancellation handshake without credentials or a running database."""

import asyncio
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from fastapi import HTTPException

from apps.api.fastapi.aegra_runtime import AegraRuntime, RetryRun
from apps.api.fastapi.cancellation import cancel_operation, execute_operation
from apps.api.fastapi.main import Run
from apps.api.fastapi.run_state import PostgresRuns, Snapshot


def operation():
    run_id = uuid4()
    snapshot = Snapshot(id=run_id, thread_id=run_id, kind="pipeline", prompt="test")
    run = Run(snapshot, operation_id=uuid4(), owner="user:alice")
    run.update = AsyncMock()
    return run


@pytest.mark.parametrize("linked", [False, True])
def test_cancel_before_dispatch_or_after_lost_link(linked):
    run = operation()
    store = Mock(spec=PostgresRuns)
    store.cancellation_requested.return_value = True
    store.find_remote.return_value = "accepted" if linked else None
    remote = Mock(spec=AegraRuntime)
    start = AsyncMock()
    asyncio.run(execute_operation(store, remote, run, start))
    start.assert_not_awaited()
    store.find_remote.assert_awaited_once_with(run.operation_id)
    assert remote.cancel.await_count == int(linked)
    run.update.assert_awaited_once_with(
        status="cancelled", approval=None, reasoning_active=False
    )


def test_normal_completion_preserves_the_result():
    run = operation()
    store = Mock(spec=PostgresRuns)
    store.cancellation_requested.return_value = False
    remote = Mock(spec=AegraRuntime)

    async def finish():
        run.snapshot = run.snapshot.advance(status="completed")

    asyncio.run(execute_operation(store, remote, run, finish))
    assert run.snapshot.status == "completed"
    remote.cancel.assert_not_awaited()
    run.update.assert_not_awaited()


def test_remote_still_running_does_not_publish_cancelled(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    run = operation()
    run.remote_run_id = "active"
    store = Mock(spec=PostgresRuns)
    store.cancellation_requested.return_value = True
    remote = AegraRuntime("http://test")
    client = Mock()
    client.runs.cancel = AsyncMock()
    client.runs.get = AsyncMock(return_value={"status": "running"})
    remote.client = client
    with pytest.raises(RetryRun):
        asyncio.run(execute_operation(store, remote, run, AsyncMock()))
    run.update.assert_not_awaited()


@pytest.mark.parametrize("outcome", ["missing", "new-operation", "cancelled"])
def test_cancel_waits_only_for_the_authorized_operation(outcome):
    run = operation()
    store = Mock(spec=PostgresRuns)
    original = uuid4()
    store.request_cancel.return_value = False
    if outcome == "cancelled":
        run.snapshot = run.snapshot.advance(status="cancelled")
    store.get.return_value = None if outcome == "missing" else run
    request = cancel_operation(store, run.snapshot.id, original, run.owner)
    if outcome == "cancelled":
        assert asyncio.run(request) == run.snapshot
    else:
        with pytest.raises(HTTPException) as error:
            asyncio.run(request)
        assert error.value.status_code == (404 if outcome == "missing" else 409)
    store.request_cancel.assert_awaited_once_with(run.snapshot.id, original, run.owner)
    store.get.assert_awaited_once_with(run.snapshot.id, owner=run.owner)


@pytest.mark.parametrize("terminal", ["success", "error", "interrupted"])
def test_cancel_after_lease_loss_only_reports_confirmed_interruption(
    monkeypatch, terminal
):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    run = operation()
    run.remote_run_id = "original"
    store = Mock(spec=PostgresRuns)
    store.cancellation_requested.return_value = True
    remote = AegraRuntime("http://test")
    client = Mock()
    client.runs.cancel = AsyncMock()
    client.runs.get = AsyncMock(
        side_effect=[{"status": "running"}, {"status": terminal}]
    )
    remote.client = client
    reattach = AsyncMock()
    asyncio.run(execute_operation(store, remote, run, reattach))
    assert client.runs.cancel.await_count == 2
    if terminal == "interrupted":
        run.update.assert_awaited_once_with(
            status="cancelled", approval=None, reasoning_active=False
        )
        store.release_cancel.assert_not_awaited()
        reattach.assert_not_awaited()
    else:
        run.update.assert_not_awaited()
        store.release_cancel.assert_awaited_once_with(run.snapshot.id, run.operation_id)
        reattach.assert_awaited_once()
        assert run.remote_run_id == "original"
