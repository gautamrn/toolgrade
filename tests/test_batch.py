import asyncio
from pathlib import Path

import pytest

from toolgrade.batch import Budget, BudgetError, plan_jobs, run_batch
from toolgrade.cases import Case
from toolgrade.connect import ConnectError
from toolgrade.models import Reply, Usage
from toolgrade.trace import Round, Run

CASES = [Case("Greet Priya.", "greet", {}), Case("Greet Leo.", "greet", {})]


def test_every_case_is_attempted_once_before_any_is_repeated():
    jobs = plan_jobs(CASES, None, 2)

    assert [(job.number, job.repeat) for job in jobs] == [(1, 1), (2, 1), (1, 2), (2, 2)]


def test_one_case_can_be_repeated():
    jobs = plan_jobs(CASES, 2, 3)

    assert [(job.number, job.repeat) for job in jobs] == [(2, 1), (2, 2), (2, 3)]


def test_the_budget_is_shared_and_checked_before_each_request():
    requests = []

    async def model(message):
        requests.append(message)
        return Reply("Hi", usage=Usage(cost=0.04))

    budget = Budget(0.10, "gpt-6-luna")

    async def spend():
        # Each case has its own conversation, but they all share the budget.
        while True:
            await budget.guard(model)("Hi")

    with pytest.raises(BudgetError, match=r"spending limit of \$0.1"):
        asyncio.run(spend())
    assert len(requests) == 3


def test_an_unknown_price_needs_an_explicit_choice():
    with pytest.raises(BudgetError, match="price of 'a-new-model' is unknown"):
        Budget(0.25, "a-new-model")

    Budget(float("inf"), "a-new-model")


class Batch:
    """Runs jobs whose outcomes are given: an error to raise, or None for success."""

    def __init__(self, *outcomes, replied=True):
        self.outcomes = list(outcomes)
        self.replied = replied
        self.saved = []

    def attempt(self, job, run):
        outcome = self.outcomes.pop(0)
        if outcome is None or self.replied:
            run.rounds.append(Round(Reply("Hi", usage=Usage(cost=0.01)), 1.0))
        if outcome is not None:
            raise outcome
        run.answer = "Hi"

    def save(self, job, run):
        self.saved.append(run)
        return Path("traces") / "case.json"

    def run(self):
        jobs = plan_jobs(CASES, None, len(self.outcomes) // 2)
        return run_batch(jobs, self.attempt, self.save)


def test_a_broken_run_does_not_stop_the_others(capsys):
    batch = Batch(None, ConnectError("the server stopped"), None, None)

    assert batch.run() == 1

    output = capsys.readouterr().out
    assert "[1/4] case 1 (normal): no calls (1.0s, $0.01000)" in output
    assert "[2/4] case 2 (normal): FAILED: the server stopped" in output
    assert "4 of 4 runs saved to traces\nFailed: 1\nCost: $0.04000" in output


@pytest.mark.parametrize(
    ("batch", "saved"),
    [
        pytest.param(
            Batch(ConnectError("no"), None, replied=False), 0, id="never-started"
        ),
        pytest.param(
            Batch(None, *[ConnectError("no")] * 3, None, None), 4, id="three-in-a-row"
        ),
        pytest.param(Batch(None, BudgetError("no"), None, None), 2, id="budget"),
        pytest.param(Batch(None, KeyboardInterrupt(), None, None), 2, id="ctrl-c"),
    ],
)
def test_a_problem_that_affects_every_run_stops_the_batch(batch, saved):
    with pytest.raises((ConnectError, BudgetError, KeyboardInterrupt)):
        batch.run()

    assert len(batch.saved) == saved
    assert all(isinstance(run, Run) for run in batch.saved)
