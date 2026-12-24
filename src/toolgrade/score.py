"""Grade a run against its case. Code checks what it can; a judge gets the rest."""

import json
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from toolgrade.cases import Case
from toolgrade.trace import TRACE_VERSION

RESULTS = {True: "right tool", False: "WRONG TOOL", None: "left for the judge"}
SKIPPED = "skipped, the run failed"


class ScoreError(Exception):
    """Traces could not be read."""


def chose_right_tool(case: Case, called: Sequence[str]) -> bool | None:
    """Whether the agent's calls match what the case expects. None if code can't tell.

    `called` has the name of every call the agent made, in order.
    """
    if case.expected_tool is None:
        # Looking around before refusing is fine, so only the answer shows a refusal.
        return None
    accepted = (case.expected_tool, *case.also_accept)
    used = any(name in accepted for name in called)
    if case.kind == "missing_info":
        # Calling the tool means the agent guessed the value instead of asking.
        return not used
    return used


def load_traces(folder: Path) -> list[dict[str, Any]]:
    """Read every trace that `run` saved in `folder`, in case order."""
    traces = []
    for path in folder.glob("case-*-run-*.json"):
        try:
            trace = json.loads(path.read_text(encoding="utf-8"))
        except OSError as error:
            raise ScoreError(f"could not read '{path}': {error.strerror}") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ScoreError(f"'{path}' is not valid JSON: {error}") from error
        if not isinstance(trace, dict) or trace.get("version") != TRACE_VERSION:
            raise ScoreError(f"'{path}' is not a trace this ToolGrade can read")
        traces.append(trace)
    if not traces:
        raise ScoreError(f"'{folder}' has no traces")
    return sorted(traces, key=lambda trace: (trace["case_number"], trace["repeat"]))


def score_trace(trace: dict[str, Any]) -> bool | None:
    item = trace["case"]
    case = Case(
        **{
            **item,
            "also_accept": tuple(item["also_accept"]),
            "missing": tuple(item["missing"]),
        }
    )
    steps = [step for round_ in trace["rounds"] for step in round_["steps"]]
    return chose_right_tool(case, [step["call"]["name"] for step in steps])


def format_scores(traces: Sequence[dict[str, Any]]) -> str:
    """Show the result of each run, then the totals."""
    lines = []
    counts: Counter[str] = Counter()
    for trace in traces:
        # A crash isn't a wrong choice, so failing the agent for it would be unfair.
        failed = trace["error"] is not None
        result = SKIPPED if failed else RESULTS[score_trace(trace)]
        counts[result] += 1
        title = f"case {trace['case_number']} run {trace['repeat']}"
        lines.append(f"{title} ({trace['case']['kind']}): {result}")

    right = counts[RESULTS[True]]
    graded = right + counts[RESULTS[False]]
    if graded:
        lines.append(f"\nRight tool: {right} of {graded} runs ({right / graded:.0%})")
    else:
        lines.append("\nRight tool: no runs that code can grade")
    if counts[RESULTS[None]]:
        lines.append(f"Left for the judge: {counts[RESULTS[None]]}")
    if counts[SKIPPED]:
        lines.append(f"Failed runs skipped: {counts[SKIPPED]}")
    return "\n".join(lines)
