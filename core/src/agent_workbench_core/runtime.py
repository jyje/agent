from collections.abc import Sequence
from functools import lru_cache
from typing import Any, TypedDict

from deepagents import create_deep_agent
from langchain.agents.middleware import AgentMiddleware
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from .a2ui import A2UI_TOOLS
from .providers import make_chat_model
from .todo_dag import DagTodoMiddleware
from .workflow_proposal import propose_workflow


class PipelineState(TypedDict, total=False):
    prompt: str
    draft: str
    result: str
    approved: bool
    findings: list[str]
    word_count: int


def draft(state: PipelineState) -> PipelineState:
    return {"draft": " ".join(state["prompt"].split())}


def extract(state: PipelineState) -> PipelineState:
    get_stream_writer()({"node": "extract", "state": "running"})
    return {"findings": state["draft"].split()}


def validate(state: PipelineState) -> PipelineState:
    get_stream_writer()({"node": "validate", "state": "running"})
    if not state["draft"]:
        raise ValueError("Draft is empty")
    return {"word_count": len(state["draft"].split())}


def publish(state: PipelineState) -> PipelineState:
    return {"result": state["draft"]}


def stop(state: PipelineState) -> PipelineState:
    return {"result": ""}


def review(state: PipelineState) -> PipelineState:
    approved = interrupt(state["draft"])
    return {"approved": approved}


workflow = StateGraph(PipelineState)
workflow.add_node("draft", draft)
workflow.add_node("review", review)
workflow.add_edge(START, "draft")
workflow.add_node("extract", extract)
workflow.add_node("validate", validate)
workflow.add_node("publish", publish)
workflow.add_node("stop", stop)
workflow.add_edge("draft", "extract")
workflow.add_edge("draft", "validate")
workflow.add_edge(["extract", "validate"], "review")
workflow.add_conditional_edges("review", lambda state: "publish" if state["approved"] else "stop",
                               {"publish": "publish", "stop": "stop"})
workflow.add_edge("publish", END)
workflow.add_edge("stop", END)
def build_pipeline(*, checkpointer=True):
    return workflow.compile(
        checkpointer=InMemorySaver() if checkpointer is True else checkpointer
    )


pipeline = build_pipeline()


@tool
def count_words(text: str) -> int:
    """Count whitespace-delimited words in the supplied text."""
    return len(text.split())


@lru_cache(maxsize=1)
def chat_agent():
    return build_chat_agent(make_chat_model())


def build_chat_agent(
    model: BaseChatModel,
    *,
    checkpointer=True,
    middleware: Sequence[AgentMiddleware[Any, Any, Any]] = (),
):
    chain: list[AgentMiddleware[Any, Any, Any]] = [DagTodoMiddleware()]
    chain.extend(middleware)
    return create_deep_agent(
        model=model,
        tools=[count_words, propose_workflow, *A2UI_TOOLS],
        middleware=chain,
        system_prompt=(
            "Respond in the user's language. Use count_words when asked to count words. "
            "When asked to plan and run a supported workflow, write the DAG to-do list with write_todos "
            "(using stable ids and depends_on edges), then call propose_workflow with executable steps and their dependencies. "
            "For 'Plan and run a text review', create four pending todos for normalize_text, count_words, "
            "uppercase and collect. Bind the original text to index 0, make 1 and 2 depend on 0, "
            "and make 3 depend on both 1 and 2. Never execute the proposed tasks yourself. "
            "For 'Plan and run an AI review', follow the same steps but use llm_review instead of uppercase. "
            "Wait for the application to obtain human approval before execution. "
            "To show the user a form or other interface, call render_surface with a flat A2UI v1.0 basic catalog "
            "component list that includes the id root, and call update_surface_data to change a shown surface. "
            "If render_surface reports an error, explain it and do not claim that anything was shown."
        ),
        checkpointer=InMemorySaver() if checkpointer is True else checkpointer,
    )
