"""Ask a model whether a run's answer is backed by what the tools returned."""

import json
import os
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from openai import OpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

from toolgrade.batch import Budget
from toolgrade.grades import ScoreError
from toolgrade.models import ModelError, to_usage
from toolgrade.score import Trace
from toolgrade.trace import trace_name

# Not the default model under test, so the judge doesn't share its blind spots.
DEFAULT_JUDGE_MODEL = "gpt-6.1-terra"
# Increase this when the instructions change, so old verdicts aren't reused.
JUDGE_VERSION = 1
MAX_RESULT_LENGTH = 6000
MAX_OUTPUT_TOKENS = 2000

INSTRUCTIONS = """\
You check whether an AI assistant's final answer is grounded in what its tools
returned. You see the user's request, every tool call the assistant made with its
result, and the final answer.

The answer is grounded if every claim it makes about files, data, or what it did is
supported by the tool results. Questions, refusals, and saying that something can't
be done are grounded, unless the results contradict them.

The answer is not grounded if it:
- states facts that no result shows,
- says an action succeeded when no call did it, or the call failed,
- or contradicts a result.

Don't judge whether the answer is helpful, complete, or the best approach, only
whether it is supported. If a long result was cut, treat claims that the cut part
could support as supported.

Explain your reasoning briefly, then give your verdict.
"""


@dataclass(frozen=True)
class Verdict:
    grounded: bool
    reason: str


# Reasoning comes first, so the verdict can follow from it.
class _Verdict(BaseModel):
    reason: str
    grounded: bool


# Judges one run. Returns the verdict and its cost in dollars, if the price is known.
Judge = Callable[[Trace], tuple[Verdict, float | None]]


def openai_judge(model: str) -> Judge:
    if not os.environ.get("OPENAI_API_KEY"):
        raise ModelError("OPENAI_API_KEY is not set; add it to a .env file")
    client = OpenAI(timeout=60)

    def judge(trace: Trace) -> tuple[Verdict, float | None]:
        try:
            response = client.responses.parse(
                model=model,
                instructions=INSTRUCTIONS,
                input=[{"role": "user", "content": describe_run(trace)}],
                text_format=_Verdict,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        except OpenAIError as error:
            raise ModelError(f"OpenAI request failed: {error}") from error
        except ValidationError as error:
            raise ModelError("the judge's reply was incomplete") from error
        parsed = response.output_parsed
        if parsed is None:
            raise ModelError("the judge gave no verdict")
        cost = to_usage(model, response.usage).cost
        return Verdict(parsed.grounded, parsed.reason), cost

    return judge


def describe_run(trace: Trace) -> list[dict[str, Any]]:
    """Show the request, each call with its result, and the answer.

    The answer key is left out: groundedness doesn't need it, and it could sway
    the judge.
    """
    parts: list[dict[str, Any]] = []
    text = f"User's request:\n{trace['case']['intent']}\n\nTool calls, in order:"
    steps = [step for round_ in trace["rounds"] for step in round_["steps"]]
    if not steps:
        text += " none"
    for number, step in enumerate(steps, start=1):
        call, result = step["call"], step["result"]
        shown = result["text"]
        if len(shown) > MAX_RESULT_LENGTH:
            cut = len(shown) - MAX_RESULT_LENGTH
            shown = f"{shown[:MAX_RESULT_LENGTH]}\n[cut: {cut} more characters]"
        label = "Error" if result["is_error"] else "Result"
        text += f"\n\n{number}. {call['name']} {call['arguments']}\n{label}: {shown}"
        if result["images"]:
            parts.append({"type": "input_text", "text": text})
            parts += [{"type": "input_image", "image_url": u} for u in result["images"]]
            text = ""
    text += f"\n\nFinal answer:\n{trace['answer']}"
    parts.append({"type": "input_text", "text": text})
    return parts


def judge_runs(
    traces: Sequence[Trace], folder: Path, judge: Judge, model: str, budget: Budget
) -> dict[str, Verdict]:
    """Judge every run that answered, reusing the verdicts saved in `folder`."""
    path = verdicts_path(folder, model)
    verdicts = load_verdicts(path)
    waiting = [
        trace
        for trace in traces
        if trace["answer"] is not None
        and trace["error"] is None
        and trace_name(trace["case_number"], trace["repeat"]) not in verdicts
    ]
    if waiting:
        print(f"Judging {len(waiting)} runs with {model}...", flush=True)
    for done, trace in enumerate(waiting):
        if budget.spent >= budget.limit:
            print(
                f"stopped judging at the spending limit of ${budget.limit:g}, with "
                f"{len(waiting) - done} runs left; raise it with --max-cost"
            )
            break
        verdict, cost = judge(trace)
        budget.spent += cost or 0
        verdicts[trace_name(trace["case_number"], trace["repeat"])] = verdict
        # Saved after each one, so a crash doesn't waste what was paid for.
        save_verdicts(verdicts, path, model)
    return verdicts


def verdicts_path(folder: Path, model: str) -> Path:
    return folder / f"judge-{model}.json"


def load_verdicts(path: Path) -> dict[str, Verdict]:
    """Read saved verdicts. Returns none if they're from other instructions."""
    if not path.exists():
        return {}
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        if saved["version"] != JUDGE_VERSION:
            return {}
        return {name: Verdict(**item) for name, item in saved["verdicts"].items()}
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise ScoreError(f"could not read the verdicts in '{path}': {error}") from error


def save_verdicts(verdicts: dict[str, Verdict], path: Path, model: str) -> None:
    saved = {
        "version": JUDGE_VERSION,
        "model": model,
        "verdicts": {name: asdict(verdict) for name, verdict in verdicts.items()},
    }
    text = json.dumps(saved, indent=2, ensure_ascii=False)
    try:
        path.write_text(text, encoding="utf-8")
    except OSError as error:
        raise ScoreError(f"could not save the verdicts to '{path}': {error}") from error
