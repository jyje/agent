"""Graphs registered with Aegra. Aegra supplies the persistent checkpointer."""

from agent_workbench_core import build_chat_agent, make_chat_model
from agent_workbench_core.runtime import workflow
from agent_workbench_core.workflow_execution import BUILTIN_TASK_HANDLERS, build_workflow_executor

pipeline = workflow.compile()
planned_workflow = build_workflow_executor(BUILTIN_TASK_HANDLERS).compile()
chat = build_chat_agent(make_chat_model(), checkpointer=None)
