"""Attempt many cases in a row, within a spending limit."""

from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from toolgrade.cases import Case, CaseError
from toolgrade.connect import ConnectError
from toolgrade.models import PRICES, Model, ModelError, Reply, ToolResult
from toolgrade.sandbox import SandboxError
from toolgrade.trace import Run, format_cost, format_run

# This many failures in a row mean that something is down, so trying more is a waste.
MAX_FAILURES_IN_A_ROW = 3


class BudgetError(Exception):
    """The spending limit was reached, or can't be enforced."""


class Budget:
    """Stops all runs together once they have spent the limit, in dollars."""

    def __init__(self, limit: float, model: str) -> None:
        if model not in PRICES and limit != float("inf"):
            raise BudgetError(
                f"the price of '{model}' is unknown, so spending can't be limited; "
                "add --max-cost inf to run without a limit"
            )
        self.limit = limit
        self.spent = 0.0

    def guard(self, model: Model) -> Model:
        """Check the limit before each request, so only the last can go over it."""

        async def send(message: str | Sequence[ToolResult]) -> Reply:
            if self.spent >= self.limit:
                raise BudgetError(
                    f"stopped at the spending limit of ${self.limit:g}; "
                    "raise it with --max-cost"
                )
            reply = await model(message)
            self.spent += reply.usage.cost or 0
            return reply

        return send


@dataclass(frozen=True)
class Job:
    """One attempt at one case."""

    number: int
    case: Case
    repeat: int


def plan_jobs(cases: Sequence[Case], number: int | None, repeats: int) -> list[Job]:
    """List the attempts to make at one case, or at all of them.

    Every case is attempted once before any is repeated, so stopping early still
    leaves results for as many cases as possible.
    """
    if number is not None and not 1 <= number <= len(cases):
        raise CaseError(f"there is no case {number}; the file has {len(cases)}")
    return [
        Job(position, case, repeat)
        for repeat in range(1, repeats + 1)
        for position, case in enumerate(cases, start=1)
        if number in (None, position)
    ]


def run_batch(
    jobs: Sequence[Job],
    attempt: Callable[[Job, Run], None],
    save: Callable[[Job, Run], Path],
) -> int:
    """Attempt every job, saving and printing each. Returns how many failed.

    One broken run doesn't stop the others, but a problem that would break them all
    does.
    """
    alone = len(jobs) == 1
    runs: list[Run] = []
    failed = in_a_row = 0
    try:
        for position, job in enumerate(jobs, start=1):
            title = f"case {job.number} ({job.case.kind})"
            if alone:
                print(f"C{title[1:]}: {job.case.intent}\n", flush=True)
            run = Run()
            fatal: BaseException | None = None
            try:
                attempt(job, run)
                in_a_row = 0
            except (BudgetError, KeyboardInterrupt) as error:
                run.error = str(error) or "interrupted"
                fatal = error
            except (ConnectError, ModelError, SandboxError) as error:
                run.error = str(error)
                in_a_row += 1
                never_started = position == 1 and not run.rounds
                if alone or never_started or in_a_row == MAX_FAILURES_IN_A_ROW:
                    fatal = error
            failed += run.error is not None
            if run.rounds or fatal is None:
                path = save(job, run)
                runs.append(run)
                if alone:
                    print(f"{format_run(run)}\nTrace: {path}")
                else:
                    count = f"[{position}/{len(jobs)}]"
                    print(f"{count} {title}: {_summarize(run)}", flush=True)
            if fatal is not None:
                raise fatal
    finally:
        if runs and not alone:
            costs = [run.totals()["cost"] for run in runs]
            total = None if None in costs else sum(costs)
            print(f"\n{len(runs)} of {len(jobs)} runs saved to {path.parent}")
            print(f"Failed: {failed}\nCost: {format_cost(total)}")
    return failed


def _summarize(run: Run) -> str:
    if run.error is not None:
        return f"FAILED: {run.error}"
    counts = Counter(step.call.name for step in run.steps)
    calls = [f"{name} x{n}" if n > 1 else name for name, n in counts.items()]
    shown = ", ".join(calls) or "no calls"
    if run.answer is None:
        shown += ", never answered"
    totals = run.totals()
    return f"{shown} ({totals['seconds']:.1f}s, {format_cost(totals['cost'])})"
