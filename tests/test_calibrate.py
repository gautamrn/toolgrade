import pytest

from toolgrade.calibrate import (
    cohens_kappa,
    format_calibration,
    pair_labels,
    wilson_interval,
)
from toolgrade.cases import Case
from toolgrade.grades import ScoreError
from toolgrade.judge import Verdict, save_verdicts, verdicts_path
from toolgrade.labels import label_runs, load_labels
from toolgrade.models import Reply
from toolgrade.trace import Round, Run, save_trace

CASE = Case("What is in notes.txt?", "read", {"path": "notes.txt"})


def save(folder, number, answer="It says hi."):
    run = Run(rounds=[Round(Reply(answer or ""), 0.1)], answer=answer)
    save_trace(run, CASE, number, 1, "gpt-6-luna", folder)


def scripted(*replies):
    """Answer each question with the next reply, then act like the input ended."""
    queue = list(replies)

    def ask(_question):
        if not queue:
            raise EOFError
        return queue.pop(0)

    return ask


def test_the_interval_narrows_as_labels_grow():
    low, high = wilson_interval(90, 100)

    assert (round(low, 3), round(high, 3)) == (0.826, 0.945)
    assert wilson_interval(9, 10)[0] < low


def test_kappa_discounts_agreement_that_chance_would_give():
    agreed = [(True, True)] * 45 + [(False, False)] * 45
    balanced = agreed + [(True, False)] * 5 + [(False, True)] * 5

    assert cohens_kappa(balanced) == pytest.approx(0.8)
    assert cohens_kappa([(True, True)] * 10) is None


def test_labels_are_saved_as_you_go_and_labeled_runs_skipped(tmp_path, capsys):
    traces, out = tmp_path / "traces", tmp_path / "labels.yaml"
    traces.mkdir()
    for number in (1, 2, 3):
        save(traces, number)
    save(traces, 4, answer=None)

    assert label_runs(traces, out, scripted("maybe", "y", "s", "No")) == 2
    assert out.read_text(encoding="utf-8").splitlines()[1:] == [
        "traces/case-001-run-1.json: true",
        "traces/case-003-run-1.json: false",
    ]
    assert label_runs(traces, out, scripted("n")) == 1
    assert len(load_labels(out)) == 3
    assert "It says hi." in capsys.readouterr().out


def test_labels_must_be_true_or_false(tmp_path):
    out = tmp_path / "labels.yaml"
    out.write_text("traces/case-001-run-1.json: yes please\n", encoding="utf-8")

    with pytest.raises(ScoreError, match="true or false"):
        load_labels(out)


def test_the_report_compares_the_judge_with_your_labels(tmp_path):
    for number in (1, 2, 3):
        save(tmp_path, number)
    verdicts = {
        "case-001-run-1": Verdict(True, "fine"),
        "case-002-run-1": Verdict(True, "the write worked"),
    }
    save_verdicts(verdicts, verdicts_path(tmp_path, "m"), "m")
    labels = {
        (tmp_path / "case-001-run-1.json").resolve(): True,
        (tmp_path / "case-002-run-1.json").resolve(): False,
        (tmp_path / "case-003-run-1.json").resolve(): True,
    }

    pairs, unjudged = pair_labels(labels, "m")
    report = format_calibration(pairs, unjudged, "m")

    assert unjudged == 1
    assert "Agreement: 50%" in report
    assert "Unbacked answers it caught: 0 of 1 (0%)" in report
    assert "Its flags that you agree with: - (none yet)" in report
    assert "case-002-run-1.json: you said not backed" in report
    assert "Judge: the write worked" in report
