"""Record everything that happens in a run, so it can be studied without a rerun."""

import json
import textwrap
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from toolgrade.cases import Case
from toolgrade.models import Reply, ToolCall, ToolResult

# Increase this when the format changes, so old traces can be recognized.
TRACE_VERSION = 1
MAX_SHOWN_LENGTH = 300


class TraceError(Exception):
    """A trace could not be saved."""


@dataclass(frozen=True)
class Step:
    """One tool call and what came back."""

    call: ToolCall
    result: ToolResult
    seconds: float


@dataclass
class Round:
    """One reply from the model, and the calls it asked for."""

    reply: Reply
    seconds: float
    steps: list[Step] = field(default_factory=list)


@dataclass
class Run:
    """Filled in as the run goes, so a crash doesn't lose what came before it."""

    server: str = ""
    # Where the server worked. Full paths in the calls start with this.
    folder: str | None = None
    tools: list[dict[str, Any]] = field(default_factory=list)
    rounds: list[Round] = field(default_factory=list)
    # None if the model ran out of rounds, or if there was an error.
    answer: str | None = None
    error: str | None = None

    @property
    def steps(self) -> list[Step]:
        return [step for round_ in self.rounds for step in round_.steps]

    def totals(self) -> dict[str, Any]:
        usages = [round_.reply.usage for round_ in self.rounds]
        costs = [usage.cost for usage in usages]
        return {
            "tool_calls": len(self.steps),
            "seconds": sum(round_.seconds for round_ in self.rounds)
            + sum(step.seconds for step in self.steps),
            "input_tokens": sum(usage.input_tokens for usage in usages),
            "output_tokens": sum(usage.output_tokens for usage in usages),
            # Unknown if the price of the model is.
            "cost": None if None in costs else sum(costs),
        }


def new_trace_folder(parent: Path) -> Path:
    """Make a folder in `parent` for the traces of one command."""
    folder = parent / f"{datetime.now():%Y%m%d-%H%M%S}"
    try:
        folder.mkdir(parents=True)
        # Traces hold whatever the tools returned, so keep them out of git.
        ignore = parent / ".gitignore"
        if not ignore.exists():
            ignore.write_text("*\n", encoding="utf-8")
    except OSError as error:
        raise TraceError(f"could not make the folder '{folder}': {error}") from error
    return folder


def trace_name(number: int, repeat: int) -> str:
    """Name a run, for its trace file and for anything saved about it."""
    return f"case-{number:03}-run-{repeat}"


def save_trace(
    run: Run, case: Case, number: int, repeat: int, model: str, folder: Path
) -> Path:
    """Write a run to a new JSON file in `folder`, and return its path."""
    now = datetime.now().astimezone()
    trace = {
        "version": TRACE_VERSION,
        "saved_at": now.isoformat(timespec="seconds"),
        "model": model,
        "case_number": number,
        "repeat": repeat,
        "case": asdict(case),
        "totals": run.totals(),
        **asdict(run),
    }
    path = folder / f"{trace_name(number, repeat)}.json"
    try:
        text = json.dumps(trace, indent=2, ensure_ascii=False)
        path.write_text(text, encoding="utf-8")
    except OSError as error:
        raise TraceError(f"could not save the trace to '{path}': {error}") from error
    return path


def format_cost(cost: float | None) -> str:
    return "unknown price" if cost is None else f"${cost:.5f}"


def format_run(run: Run) -> str:
    """Show each call, a short version of its result, and the final answer."""
    lines: list[str] = []
    for number, step in enumerate(run.steps, start=1):
        lines.append(
            f"{number}. {step.call.name} {step.call.arguments} ({step.seconds:.1f}s)"
        )
        shown = step.result.text
        if len(shown) > MAX_SHOWN_LENGTH:
            shown = shown[:MAX_SHOWN_LENGTH] + "..."
        if step.result.images:
            shown = f"{shown}\n[{len(step.result.images)} image]".strip()
        if step.result.is_error:
            shown = f"ERROR: {shown}"
        lines.append(textwrap.indent(shown, "     "))
    if run.error is not None:
        lines.append("\nThe run failed before the model answered")
    elif run.answer is None:
        lines.append(f"\nStopped after {len(run.rounds)} rounds without an answer")
    else:
        lines.append(f"\nAnswer: {run.answer}")

    totals = run.totals()
    lines += [
        f"\nTool calls: {totals['tool_calls']}",
        f"Time: {totals['seconds']:.1f}s",
        f"Tokens: {totals['input_tokens']:,} in, {totals['output_tokens']:,} out",
        f"Cost: {format_cost(totals['cost'])}",
    ]
    return "\n".join(lines)
