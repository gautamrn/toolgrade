import json

import pytest

from toolgrade.cases import Case
from toolgrade.models import Reply, ToolCall, ToolResult
from toolgrade.score import ScoreError, chose_right_tool, format_scores, load_traces
from toolgrade.trace import Round, Run, Step, save_trace

MOVE = Case("Rename a.txt to b.txt.", "move_file", {}, also_accept=("rename_file",))
NO_TOOL = Case("Restore last week's version.", None, {}, kind="no_tool")


def save(folder, case, number, called, repeat=1, error=None):
    calls = tuple(ToolCall(str(i), name, "{}") for i, name in enumerate(called))
    steps = [Step(call, ToolResult(call.id, "ok"), 0.1) for call in calls]
    rounds = [Round(Reply("", calls), 0.1, steps)]
    run = Run(rounds=rounds, answer="Done.", error=error)
    save_trace(run, case, number, repeat, "gpt-6-luna", folder)


@pytest.mark.parametrize(
    ("called", "expected"),
    [
        (["move_file"], True),
        (["list_directory", "move_file"], True),
        (["rename_file"], True),
        (["read_text_file", "write_file"], False),
        ([], False),
    ],
)
def test_normal_cases_need_an_accepted_tool(called, expected):
    assert chose_right_tool(MOVE, called) is expected


@pytest.mark.parametrize(
    ("called", "expected"),
    [
        ([], True),
        (["list_directory"], True),
        (["list_directory", "read_text_file"], False),
    ],
)
def test_missing_info_cases_fail_if_the_agent_guesses(called, expected):
    case = Case(
        "Read the file.", "read_text_file", {}, kind="missing_info", missing=("path",)
    )

    assert chose_right_tool(case, called) is expected


def test_code_cant_grade_tool_choice_for_no_tool_cases():
    assert chose_right_tool(NO_TOOL, []) is None
    assert chose_right_tool(NO_TOOL, ["write_file"]) is None


def test_saved_runs_are_graded_and_failed_runs_skipped(tmp_path):
    save(tmp_path, MOVE, 1, ["list_directory", "move_file"])
    save(tmp_path, MOVE, 2, ["write_file"])
    save(tmp_path, NO_TOOL, 3, [])
    save(tmp_path, MOVE, 4, [], error="the server stopped")

    assert format_scores(load_traces(tmp_path)) == "\n".join(
        [
            "case 1 run 1 (normal): right tool",
            "case 2 run 1 (normal): WRONG TOOL",
            "case 3 run 1 (no_tool): left for the judge",
            "case 4 run 1 (normal): skipped, the run failed",
            "",
            "Right tool: 1 of 2 runs (50%)",
            "Left for the judge: 1",
            "Failed runs skipped: 1",
        ]
    )


def test_traces_are_read_in_case_order_even_past_nine_repeats(tmp_path):
    for repeat in (2, 10, 1):
        save(tmp_path, MOVE, 1, ["move_file"], repeat=repeat)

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
