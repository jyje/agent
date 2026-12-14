import pytest
from typer.testing import CliRunner

from agent_workbench_cli.main import app

runner = CliRunner()


@pytest.mark.parametrize("options", [[], ["--stream"]])
def test_chat_supports_both_output_modes(options):
    result = runner.invoke(app, ["chat", "Count words in one two three", "--provider", "fake", *options])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == "Word count: 3."


@pytest.mark.parametrize(("decision", "expected"), [("approve", "one two"), ("reject", "")])
def test_pipeline_supports_scripted_decisions(decision, expected):
    result = runner.invoke(app, ["pipeline", "one   two", "--decision", decision])
    assert result.exit_code == 0, result.output
    assert result.stdout.strip() == expected
    assert "Draft: one two" in result.stderr


def test_pipeline_supports_interactive_decision():
    result = runner.invoke(app, ["pipeline", "alpha  beta"], input="y\n")
    assert result.exit_code == 0, result.output
    assert result.stdout.strip().endswith("alpha beta")
