"""Isolate direct-mode SQLite persistence per test without touching user home state."""

import pytest


@pytest.fixture(autouse=True)
def isolated_direct_store(tmp_path, monkeypatch):
    db_path = tmp_path / "orbit-test.sqlite3"
    monkeypatch.setenv("AGENT_STATE_PATH", str(db_path))
    from apps.api.fastapi import main, observability, session_model

    main.runs.clear()
    observability.recent.clear()
    main.configure_direct_store(db_path)
    yield db_path
    main.runs.clear()
    observability.recent.clear()
    if main.store is not None and hasattr(main.store, "close"):
        main.store.close()
    session_model.grants.clear()
