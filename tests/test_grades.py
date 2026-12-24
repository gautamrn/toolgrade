import json

import pytest

from toolgrade.cases import Case
from toolgrade.grades import ScoreError, format_scores, load_traces
from toolgrade.models import Reply, ToolCall, ToolResult
from toolgrade.trace import Round, Run, Step, save_trace

MOVE = Case("Rename a.txt to b.txt.", "move_file", {"source": "a.txt"})
NO_TOOL = Case("Restore last week's version.", None, {}, kind="no_tool")


def save(folder, case, number, calls, repeat=1, error=None):
    """Save a run in which the agent made `calls`, as (name, arguments) pairs."""
    tool_calls = [
        ToolCall(str(index), name, json.dumps(arguments))
        for index, (name, arguments) in enumerate(calls)
    ]
    steps = [Step(call, ToolResult(call.id, "ok"), 0.1) for call in tool_calls]
    rounds = [Round(Reply("", tuple(tool_calls)), 0.1, steps)]
    run = Run(rounds=rounds, answer="Done.", error=error)
    save_trace(run, case, number, repeat, "gpt-6-luna", folder)


def test_saved_runs_are_graded_and_failed_runs_skipped(tmp_path):
    save(tmp_path, MOVE, 1, [("list_directory", {}), ("move_file", {"source": "a.txt"})])
    save(tmp_path, MOVE, 2, [("move_file", {"source": "b.txt"})])
    save(tmp_path, MOVE, 3, [("write_file", {})])
    save(tmp_path, NO_TOOL, 4, [])
    save(tmp_path, MOVE, 5, [], error="the server stopped")

    lines = format_scores(load_traces(tmp_path)).splitlines()

    assert lines[:6] == [
        "CASE  RUN  KIND     TOOL  ARGUMENTS  CALLS  RECOVERY",
        "1     1    normal   pass  pass       pass   -",
        "2     1    normal   pass  FAIL       pass   -",
        "3     1    normal   FAIL  -          pass   -",
        "4     1    no_tool  -     -          -      -",
        "5     1    normal   skipped, the run failed",
    ]
    assert "Tool: 2 of 3 passed (67%)" in lines
    assert "Arguments: 1 of 2 passed (50%)" in lines
    assert "Failed runs skipped: 1" in lines


def test_cases_whose_result_changed_between_repeats_are_listed(tmp_path):
    right = ("move_file", {"source": "a.txt"})
    save(tmp_path, MOVE, 1, [right], repeat=1)
    save(tmp_path, MOVE, 1, [right], repeat=2)
    save(tmp_path, MOVE, 2, [right], repeat=1)
    save(tmp_path, MOVE, 2, [("write_file", {})], repeat=2)

    lines = format_scores(load_traces(tmp_path)).splitlines()

    assert lines[-1] == "Changed between repeats: case 2 (tool, arguments)"


def test_repeats_are_only_mentioned_when_there_were_some(tmp_path):
    save(tmp_path, MOVE, 1, [("move_file", {"source": "a.txt"})])

    assert "repeats" not in format_scores(load_traces(tmp_path))


def test_traces_are_read_in_case_order_even_past_nine_repeats(tmp_path):
    for repeat in (2, 10, 1):
        save(tmp_path, MOVE, 1, [("move_file", {})], repeat=repeat)

    assert [trace["repeat"] for trace in load_traces(tmp_path)] == [1, 2, 10]


def test_unreadable_traces_give_a_clear_error(tmp_path):
    with pytest.raises(ScoreError, match="has no traces"):
        load_traces(tmp_path)

    (tmp_path / "case-001-run-1.json").write_text("{", encoding="utf-8")
    with pytest.raises(ScoreError, match="not valid JSON"):
        load_traces(tmp_path)

    (tmp_path / "case-001-run-1.json").write_text(json.dumps({"version": 99}))
    with pytest.raises(ScoreError, match="not a trace this ToolGrade can read"):
        load_traces(tmp_path)
