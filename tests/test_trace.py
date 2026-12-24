import json

import pytest

from toolgrade.cases import Case
from toolgrade.models import Reply, ToolCall, ToolResult, Usage
from toolgrade.trace import (
    Round,
    Run,
    Step,
    TraceError,
    format_run,
    new_trace_folder,
    save_trace,
)

CASE = Case("Greet Zoë.", "greet", {"name": "Zoë"})


def make_run(cost=0.25):
    call = ToolCall("id-1", "greet", '{"name": "Zoë"}')
    step = Step(call, ToolResult("id-1", "Hello! " * 100), 0.5)
    asked = Reply("", (call,), Usage(1000, 0, 0, 10, cost))
    answered = Reply("Done.", (), Usage(1200, 1000, 0, 20, cost))
    rounds = [Round(asked, 1.0, [step]), Round(answered, 2.0)]
    return Run(server="demo", rounds=rounds, answer="Done.")


def test_a_trace_keeps_everything(tmp_path):
    path = save_trace(make_run(), CASE, 3, 2, "some-model", tmp_path)

    trace = json.loads(path.read_text(encoding="utf-8"))
    assert trace["model"] == "some-model"
    assert path.name == "case-003-run-2.json"
    assert (trace["case_number"], trace["repeat"]) == (3, 2)
    assert trace["case"]["expected_tool"] == "greet"
    [step] = trace["rounds"][0]["steps"]
    assert step["call"]["arguments"] == '{"name": "Zoë"}'
    assert step["result"]["text"] == "Hello! " * 100
    assert trace["answer"] == "Done."
    assert trace["totals"] == {
        "tool_calls": 1,
        "seconds": 3.5,
        "input_tokens": 2200,
        "output_tokens": 30,
        "cost": 0.5,
    }


def test_traces_are_kept_out_of_git(tmp_path):
    folder = new_trace_folder(tmp_path / "traces")

    assert folder.is_dir()
    assert (tmp_path / "traces" / ".gitignore").read_text("utf-8") == "*\n"


def test_a_trace_that_cannot_be_saved_is_reported(tmp_path):
    file = tmp_path / "traces"
    file.write_text("a file, not a folder", encoding="utf-8")

    with pytest.raises(TraceError, match="could not make the folder"):
        new_trace_folder(file)
    with pytest.raises(TraceError, match="could not save the trace"):
        save_trace(make_run(), CASE, 3, 2, "some-model", file)


def test_the_summary_shows_totals_and_shortens_results():
    shown = format_run(make_run())

    assert '1. greet {"name": "Zoë"} (0.5s)' in shown
    assert "Hello! " * 100 not in shown
    assert "Time: 3.5s\nTokens: 2,200 in, 30 out\nCost: $0.50000" in shown


def test_an_unknown_price_is_not_shown_as_free():
    assert "Cost: unknown price" in format_run(make_run(cost=None))
