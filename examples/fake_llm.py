"""Run a LangChain chain, a LangGraph node, or a Deep Agents tool call offline."""
import argparse
from collections.abc import Iterator

from deepagents import create_deep_agent
from langchain_core.messages import HumanMessage
from langchain_core.prompts import ChatPromptTemplate
from langgraph.graph import END, START, MessagesState, StateGraph

from agent_workbench_core import FakeLLM, FakeRule
from agent_workbench_core.runtime import count_words


def langchain_example(stream: bool) -> Iterator[str]:
    model = FakeLLM(rules=(FakeRule(r"^greet (.+)$", "Hello, {1}!"),))
    chain = ChatPromptTemplate.from_template("greet {name}") | model
    input_ = {"name": "Ada"}
    if stream:
        yield from (chunk.text for chunk in chain.stream(input_))
    else:
        yield chain.invoke(input_).text


def langgraph_example(stream: bool) -> Iterator[str]:
    model = FakeLLM(rules=(FakeRule(r"^classify: (.+)$", "Category: {1}"),))
    builder = StateGraph(MessagesState)
    builder.add_node("classify", lambda state: {"messages": [model.invoke(state["messages"])]})
    builder.add_edge(START, "classify")
    builder.add_edge("classify", END)
    yield from final_text(builder.compile(), "classify: support", stream)


def deepagents_example(stream: bool) -> Iterator[str]:
    yield from final_text(create_deep_agent(model=FakeLLM(), tools=[count_words]),
                      "Count words in one two three", stream)


def final_text(graph, prompt: str, stream: bool) -> Iterator[str]:
    payload = {"messages": [HumanMessage(content=prompt)]}
    if stream:
        for message, _ in graph.stream(payload, stream_mode="messages"):
            if message.type in {"ai", "AIMessageChunk"}:
                yield message.text
    else:
        yield graph.invoke(payload)["messages"][-1].text


def main() -> None:
    scenarios = {"langchain": langchain_example, "langgraph": langgraph_example, "deepagents": deepagents_example}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=scenarios)
    parser.add_argument("--stream", action="store_true")
    args = parser.parse_args()
    for chunk in scenarios[args.scenario](args.stream):
        print(chunk, end="", flush=True)
    print()


if __name__ == "__main__":
    main()
