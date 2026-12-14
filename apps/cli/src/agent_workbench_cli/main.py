"""Run the Python agent SDK directly from the terminal."""

from enum import Enum
from typing import Annotated
from uuid import uuid4

import typer
from langchain_core.messages import AIMessageChunk
from langgraph.types import Command

from agent_workbench_core import ProviderConfigurationError, build_chat_agent, make_chat_model, pipeline

app = typer.Typer(no_args_is_help=True)


class Decision(str, Enum):
    approve = "approve"
    reject = "reject"


@app.command()
def chat(
    prompt: Annotated[str, typer.Argument(help="Message to send to the agent")],
    provider: Annotated[str | None, typer.Option(help="Override LLM_PROVIDER")] = None,
    model: Annotated[str | None, typer.Option(help="Override LLM_MODEL")] = None,
    stream: Annotated[bool, typer.Option(help="Print text as it is generated")] = False,
) -> None:
    """Run one Deep Agents turn."""
    try:
        agent = build_chat_agent(make_chat_model(provider=provider, model=model))
    except ProviderConfigurationError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    inputs = {"messages": [{"role": "user", "content": prompt}]}
    config = {"configurable": {"thread_id": str(uuid4())}}
    if stream:
        for message, _ in agent.stream(inputs, config, stream_mode="messages"):
            if isinstance(message, AIMessageChunk) and message.text:
                typer.echo(message.text, nl=False)
        typer.echo()
    else:
        typer.echo(agent.invoke(inputs, config)["messages"][-1].text)


@app.command("pipeline")
def run_pipeline(
    prompt: Annotated[str, typer.Argument(help="Text to normalize and review")],
    decision: Annotated[Decision | None, typer.Option(help="Supply a decision without prompting")] = None,
) -> None:
    """Create a draft and resume the LangGraph pipeline after a decision."""
    if not prompt.strip():
        raise typer.BadParameter("Provide pipeline text.", param_hint="prompt")
    config = {"configurable": {"thread_id": str(uuid4())}}
    paused = pipeline.invoke({"prompt": prompt}, config)
    typer.echo(f"Draft: {paused['__interrupt__'][0].value}", err=True)
    approved = typer.confirm("Approve draft?") if decision is None else decision == Decision.approve
    result = pipeline.invoke(Command(resume=approved), config)
    if result["approved"]:
        typer.echo(result["result"])
    else:
        typer.echo("Draft rejected.", err=True)
