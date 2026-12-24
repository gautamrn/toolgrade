"""Grade a folder of traces and show the results."""

import json
from collections import Counter
from collections.abc import Mapping, Sequence
from pathlib import Path

from toolgrade.score import DIMENSIONS, Trace, score_trace
from toolgrade.trace import TRACE_VERSION, trace_name

MARKS = {True: "pass", False: "FAIL", None: "-"}


class ScoreError(Exception):
    """Traces could not be read."""


def load_traces(folder: Path) -> list[Trace]:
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


def format_scores(
    traces: Sequence[Trace], grounded: Mapping[str, bool] | None = None
) -> str:
    """Show a row for each run, then how many passed on each dimension.

    `grounded` has the judge's verdict for each run it judged, by trace name.
    """
    dimensions = DIMENSIONS if grounded is None else (*DIMENSIONS, "grounded")
    header = ["CASE", "RUN", "KIND", *(name.upper() for name in dimensions)]
    rows = [header]
    totals = {name: Counter[bool | None]() for name in dimensions}
    skipped = 0
    for trace in traces:
        number, repeat = str(trace["case_number"]), str(trace["repeat"])
        start = [number, repeat, trace["case"]["kind"]]
        # A crash isn't a wrong choice, so failing the agent for it would be unfair.
        if trace["error"] is not None:
            skipped += 1
            rows.append([*start, "skipped, the run failed"])
            continue
        scores = score_trace(trace)
        if grounded is not None:
            name = trace_name(trace["case_number"], trace["repeat"])
            scores["grounded"] = grounded.get(name)
        for name, result in scores.items():
            totals[name][result] += 1
        rows.append([*start, *(MARKS[result] for result in scores.values())])

    lines = _align(rows, len(header))
    lines.append("- means the check doesn't apply, or code can't tell\n")
    for name in dimensions:
        passed, graded = totals[name][True], totals[name][True] + totals[name][False]
        share = f"{passed} of {graded} passed ({passed / max(graded, 1):.0%})"
        lines.append(f"{name.capitalize()}: {share if graded else '-'}")
    if skipped:
        lines.append(f"Failed runs skipped: {skipped}")
    return "\n".join(lines)


def _align(rows: Sequence[Sequence[str]], columns: int) -> list[str]:
    full = [row for row in rows if len(row) == columns]
    widths = [max(len(row[index]) for row in full) for index in range(columns)]
    return [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()
        for row in rows
    ]
