import asyncio
import json
import sys
from pathlib import Path

import pytest
from mcp import StdioServerParameters

from toolgrade.cli import main
from toolgrade.connect import ConnectError
from toolgrade.models import ModelError, Reply, ToolCall, ToolResult
from toolgrade.run import MAX_ROUNDS, run_request
from toolgrade.trace import Run

SERVERS = Path(__file__).parent / "servers"
DEMO = StdioServerParameters(command=sys.executable, args=[str(SERVERS / "demo.py")])
FILES = StdioServerParameters(command=sys.executable, args=[str(SERVERS / "files.py")])


class ScriptedModel:
    """Gives prepared replies, repeating the last, and records what it was sent."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.received = []

    async def __call__(self, message):
        self.received.append(message)
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]


def call(name, arguments):
    return Reply("", (ToolCall("id-1", name, arguments),))


def run(model, server=DEMO):
    record = Run()
    asyncio.run(
        run_request("Greet Priya.", server, None, lambda tools: model, 30, record)
    )
    return record


def test_the_model_gets_the_request_then_each_result():
    model = ScriptedModel(call("greet", '{"name": "Priya"}'), Reply("I said hello."))

    result = run(model)

    assert model.received == ["Greet Priya.", [ToolResult("id-1", "Hello, Priya!")]]
    assert result.answer == "I said hello."
    assert [step.call.name for step in result.steps] == ["greet"]
    assert result.server == "demo"
    assert [tool["name"] for tool in result.tools] == ["add", "greet"]


@pytest.mark.parametrize(
    ("bad_call", "message"),
    [
        (call("greet", '{"name": '), "not valid JSON"),
        (call("greet", '["Priya"]'), "not a JSON object"),
        (call("greet", "{}"), "Field required"),
        (call("wave", "{}"), "Unknown tool"),
    ],
)
def test_the_model_is_told_when_a_call_fails(bad_call, message):
    model = ScriptedModel(bad_call, Reply("Sorry."))

    result = run(model)

    [[sent]] = model.received[1:]
    assert sent.is_error
    assert message in sent.text
    assert result.answer == "Sorry."


def test_a_model_that_never_answers_is_stopped():
    model = ScriptedModel(call("greet", '{"name": "Priya"}'))

    result = run(model)

    assert result.answer is None
    assert len(model.received) == MAX_ROUNDS


def test_a_crashed_server_ends_the_run():
    model = ScriptedModel(call("crash", "{}"), Reply("Sorry."))

    with pytest.raises(ConnectError, match="the server stopped during 'crash'"):
        run(model, FILES)


@pytest.fixture
def cases(tmp_path):
    path = tmp_path / "cases.yaml"
    path.write_text(
        "- {intent: Delete old.txt., expected_tool: delete, arguments: {path: old.txt}}",
        encoding="utf-8",
    )
    return str(path)


def test_run_command_changes_only_the_copy(cases, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    model = ScriptedModel(call("delete", '{"path": "old.txt"}'), Reply("Deleted."))
    monkeypatch.setattr("toolgrade.cli.openai_model", lambda name, tools: model)
    folder = tmp_path / "practice"
    folder.mkdir()
    (folder / "old.txt").touch()
    (folder / "new.txt").touch()

    options = ["--case", "1", "--files", str(folder), cases]
    exit_code = main(["run", *options, FILES.command, *FILES.args])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert '1. delete {"path": "old.txt"}' in output
    assert "left: ['new.txt']" in output
    assert "Answer: Deleted." in output
    assert (folder / "old.txt").exists()
    [path] = (tmp_path / "traces").glob("*/*.json")
    assert f"Trace: {path.relative_to(tmp_path)}" in output
    assert json.loads(path.read_text("utf-8"))["folder"].endswith("practice")


def test_run_command_saves_a_run_that_fails(cases, tmp_path, monkeypatch, capsys):
    model = ScriptedModel(call("crash", "{}"))
    monkeypatch.setattr("toolgrade.cli.openai_model", lambda name, tools: model)

    options = ["--case", "1", "--traces", str(tmp_path / "saved"), cases]
    exit_code = main(["run", *options, FILES.command, *FILES.args])

    assert exit_code == 1
    assert "error: the server stopped during 'crash'" in capsys.readouterr().err
    [path] = (tmp_path / "saved").glob("*/*.json")
    trace = json.loads(path.read_text("utf-8"))
    assert trace["error"] == "the server stopped during 'crash'"
    assert trace["rounds"][0]["reply"]["calls"][0]["name"] == "crash"


def test_run_command_rejects_a_case_that_does_not_exist(cases, capsys):
    exit_code = main(["run", "--case", "2", cases, FILES.command, *FILES.args])

    assert exit_code == 1
    assert "there is no case 2; the file has 1" in capsys.readouterr().err


def test_run_command_needs_an_api_key(cases, tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)

    exit_code = main(["run", "--case", "1", cases, FILES.command, *FILES.args])

    assert exit_code == 1
    assert "error: OPENAI_API_KEY is not set" in capsys.readouterr().err


def test_a_cut_off_reply_ends_the_run():
    model = ScriptedModel(Reply("I was about to", cut_off=True))

    with pytest.raises(ModelError, match="got cut off"):
        run(model)


def test_run_command_attempts_every_case_and_repeats(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        "toolgrade.cli.openai_model",
        lambda name, tools: ScriptedModel(call("greet", '{"name": "Leo"}'), Reply("Hi.")),
    )
    cases = tmp_path / "cases.yaml"
    case = "- {intent: Greet Leo., expected_tool: greet, arguments: {name: Leo}}\n"
    cases.write_text(case * 2, encoding="utf-8")

    options = ["--repeat", "2", "--max-cost", "inf", str(cases)]
    exit_code = main(["run", *options, DEMO.command, *DEMO.args])

    output = capsys.readouterr().out
    assert exit_code == 0
    assert "[4/4] case 2 (normal): greet (" in output
    assert "4 of 4 runs saved to traces" in output
    names = sorted(path.name for path in (tmp_path / "traces").glob("*/*"))
    assert names == [
        "case-001-run-1.json",
        "case-001-run-2.json",
        "case-002-run-1.json",
        "case-002-run-2.json",
        "server.log",
    ]


@pytest.mark.parametrize(
    "option", [["--repeat", "0"], ["--max-cost", "0"], ["--max-cost", "nan"]]
)
def test_run_command_rejects_limits_that_make_no_sense(option, cases):
    with pytest.raises(SystemExit):
        main(["run", *option, cases, DEMO.command, *DEMO.args])
