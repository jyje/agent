"""Verify FastAPI streams DAG todo dependencies and preserves task IDs across turns."""

import asyncio
import json

from httpx import ASGITransport, AsyncClient

from apps.api.fastapi.main import app, chat_agent


def test_chat_write_todos_streams_dag_dependencies_and_updates_across_turns(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    chat_agent.cache_clear()

    async def verify():
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = (
                await client.post(
                    "/runs",
                    json={"kind": "chat", "prompt": "Remember this document title: Orbit DAG"},
                )
            ).raise_for_status().json()
            await client.get(f"/runs/{first['id']}/events")

            second = (
                await client.post(
                    "/runs",
                    json={
                        "kind": "chat",
                        "thread_id": first["thread_id"],
                        "prompt": "Create a to-do list for the document we discussed.",
                    },
                )
            ).raise_for_status().json()
            events2 = await client.get(f"/runs/{second['id']}/events")
            frames2 = [
                json.loads(row[6:])
                for row in events2.text.splitlines()
                if row.startswith("data: ")
            ]
            final2 = frames2[-1]
            assert final2["status"] == "completed"
            assert len(final2["workflow_tasks"]) == 4
            assert len(final2["workflow_plan"]["dependencies"]) == 4
            ids2 = [task["task_id"] for task in final2["workflow_tasks"]]
            deps2 = {
                (edge["from_task_id"], edge["to_task_id"])
                for edge in final2["workflow_plan"]["dependencies"]
            }
            assert deps2 == {
                (ids2[0], ids2[1]),
                (ids2[0], ids2[2]),
                (ids2[1], ids2[3]),
                (ids2[2], ids2[3]),
            }

            third = (
                await client.post(
                    "/runs",
                    json={
                        "kind": "chat",
                        "thread_id": first["thread_id"],
                        "prompt": "Mark the first task in that list complete and start the second.",
                    },
                )
            ).raise_for_status().json()
            await client.get(f"/runs/{third['id']}/events")
            final3 = (await client.get(f"/runs/{third['id']}")).raise_for_status().json()
            assert [task["task_id"] for task in final3["workflow_tasks"]] == ids2
            assert [task["status"] for task in final3["workflow_tasks"]] == [
                "completed",
                "in_progress",
                "pending",
                "pending",
            ]
            assert final3["workflow_plan"]["dependencies"] == final2["workflow_plan"]["dependencies"]

    asyncio.run(verify())
