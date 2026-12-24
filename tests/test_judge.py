import json

from toolgrade.batch import Budget
from toolgrade.cases import Case
from toolgrade.grades import format_scores, load_traces
from toolgrade.judge import (
    MAX_RESULT_LENGTH,
    Verdict,
    describe_run,
    judge_runs,
    verdicts_path,
)
from toolgrade.models import Reply, ToolCall, ToolResult
from toolgrade.trace import Round, Run, Step, save_trace

CASE = Case("Restore incident.txt to last week's version.", "write_file", {})


def save(folder, number, results=(), answer="Done.", error=None):
    """Save a run whose calls returned `results`, as ToolResults."""
    calls = tuple(ToolCall(r.call_id, "read", "{}") for r in results)
    steps = [Step(call, result, 0.1) for call, result in zip(calls, results)]
    run = Run(rounds=[Round(Reply("", calls), 0.1, steps)], answer=answer, error=error)
    save_trace(run, CASE, number, 1, "gpt-6-luna", folder)


class FakeJudge:
    def __init__(self, cost=0.01):
        self.judged = []
        self.cost = cost

    def __call__(self, trace):
        self.judged.append(trace["case_number"])
        return Verdict(trace["case_number"] != 2, "because"), self.cost


def test_the_judge_sees_calls_results_and_answer_but_not_the_answer_key(tmp_path):
    results = (
        ToolResult("1", "x" * (MAX_RESULT_LENGTH + 5)),
        ToolResult("2", "No such file", is_error=True),
        ToolResult("3", "", images=("data:image/png;base64,AAAA",)),
    )
    save(tmp_path, 1, results, answer="Restored it.")

    parts = describe_run(load_traces(tmp_path)[0])
    text = "".join(part.get("text", "") for part in parts)

    assert CASE.intent in text
    assert "[cut: 5 more characters]" in text
    assert "Error: No such file" in text
    assert text.endswith("Final answer:\nRestored it.")
    assert "write_file" not in text
    assert {"type": "input_image", "image_url": "data:image/png;base64,AAAA"} in parts


def test_only_answered_runs_are_judged_and_verdicts_are_reused(tmp_path):
    save(tmp_path, 1)
    save(tmp_path, 2)
    save(tmp_path, 3, answer=None)
    save(tmp_path, 4, error="the server stopped")
    traces = load_traces(tmp_path)
    judge = FakeJudge()

    verdicts = judge_runs(traces, tmp_path, judge, "m", Budget(1, "gpt-6-luna"))
    again = judge_runs(traces, tmp_path, FakeJudge(), "m", Budget(1, "gpt-6-luna"))

    assert judge.judged == [1, 2]
    assert again == verdicts == {
        "case-001-run-1": Verdict(True, "because"),
        "case-002-run-1": Verdict(False, "because"),
    }


def test_verdicts_from_older_instructions_are_redone(tmp_path):
    save(tmp_path, 1)
    old = {"version": 0, "model": "m", "verdicts": {"case-001-run-1": {}}}
    verdicts_path(tmp_path, "m").write_text(json.dumps(old), encoding="utf-8")
    judge = FakeJudge()

    judge_runs(load_traces(tmp_path), tmp_path, judge, "m", Budget(1, "gpt-6-luna"))

    assert judge.judged == [1]


def test_judging_stops_at_the_spending_limit(tmp_path, capsys):
    for number in (1, 2, 3):
        save(tmp_path, number)
    judge = FakeJudge(cost=0.3)

    judge_runs(load_traces(tmp_path), tmp_path, judge, "m", Budget(0.5, "gpt-6-luna"))

    assert judge.judged == [1, 2]
    assert "with 1 runs left" in capsys.readouterr().out


def test_verdicts_are_a_column_in_the_scores(tmp_path):
    save(tmp_path, 1)
    save(tmp_path, 2)

    grounded = {"case-001-run-1": True, "case-002-run-1": False}
    lines = format_scores(load_traces(tmp_path), grounded).splitlines()

    assert lines[0].endswith("RECOVERY  GROUNDED")
    assert lines[1].endswith("pass")
    assert lines[2].endswith("FAIL")
    assert "Grounded: 1 of 2 passed (50%)" in lines
