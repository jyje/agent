"""Verify durable SQLite LangGraph checkpoints across close and reopen."""

import asyncio
import os

from langgraph.types import Command

from agent_workbench_core import (
    FakeLLM,
    SqliteCheckpointSaver,
    build_chat_agent,
    build_pipeline,
)


def test_sqlite_checkpointer_resumes_pipeline_and_chat_after_reopen(tmp_path):
    db_path = tmp_path / "checkpoints.sqlite3"

    async def run_before_restart():
        saver = SqliteCheckpointSaver(db_path)
        try:
            pipe = build_pipeline(checkpointer=saver)
            async for _ in pipe.astream(
                {"prompt": "alpha   beta"},
                {"configurable": {"thread_id": "pipe-1"}},
                stream_mode=["updates"],
            ):
                pass
            agent = build_chat_agent(FakeLLM(), checkpointer=saver)
            await agent.ainvoke(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": "Remember this document title: Recovery Guide",
                        }
                    ]
                },
                {"configurable": {"thread_id": "chat-1"}},
            )
        finally:
            saver.close()

    async def run_after_restart():
        saver = SqliteCheckpointSaver(db_path)
        try:
            pipe = build_pipeline(checkpointer=saver)
            cfg = {"configurable": {"thread_id": "pipe-1"}}
            async for _ in pipe.astream(
                Command(resume=True), cfg, stream_mode=["updates"]
            ):
                pass
            pipe_state = await pipe.aget_state(cfg)
            assert pipe_state.values["approved"] is True
            assert pipe_state.values["result"] == "alpha beta"

            agent = build_chat_agent(FakeLLM(), checkpointer=saver)
            chat_cfg = {"configurable": {"thread_id": "chat-1"}}
            await agent.ainvoke(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": "Create a to-do list for the document we discussed.",
                        }
                    ]
                },
                chat_cfg,
            )
            chat_state = await agent.aget_state(chat_cfg)
            assert chat_state.values["todos"][0]["content"] == "Review Recovery Guide"

            history = [item async for item in saver.alist(chat_cfg, limit=2)]
            assert len(history) == 2

            await saver.adelete_thread("chat-1")
            assert await saver.aget_tuple(chat_cfg) is None
        finally:
            saver.close()

    asyncio.run(run_before_restart())
    if os.name == "posix":
        assert db_path.stat().st_mode & 0o777 == 0o600
    asyncio.run(run_after_restart())
