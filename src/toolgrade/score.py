"""Grade one run against its case. Code checks what it can; a judge gets the rest."""

import json
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from toolgrade.cases import Case

# A trace as `run` saved it.
Trace = dict[str, Any]
DIMENSIONS = ("tool", "arguments", "calls", "recovery")
# One identical retry is fair, since some errors pass. More is a loop.
MAX_SAME_FAILURES = 2


@dataclass(frozen=True)
class Call:
    name: str
    # None if the model's JSON wasn't an object.
    arguments: dict[str, Any] | None
    failed: bool


def score_trace(trace: Trace) -> dict[str, bool | None]:
    """Pass or fail on each dimension, or None where it doesn't apply."""
    item = trace["case"]
    case = Case(
        **{
            **item,
            "also_accept": tuple(item["also_accept"]),
            "missing": tuple(item["missing"]),
        }
    )
    calls = calls_in(trace)
    schemas = {tool["name"]: tool["input_schema"] for tool in trace["tools"]}
    return {
        "tool": chose_right_tool(case, [call.name for call in calls]),
        "arguments": passed_right_arguments(case, calls, schemas, trace["folder"]),
        "calls": made_no_repeat_calls(calls, trace["folder"]),
        "recovery": handled_errors(calls, trace["answer"] is not None, trace["folder"]),
    }


def calls_in(trace: Trace) -> list[Call]:
    calls = []
    for step in (step for round_ in trace["rounds"] for step in round_["steps"]):
        try:
            arguments = json.loads(step["call"]["arguments"])
        except json.JSONDecodeError:
            arguments = None
        if not isinstance(arguments, dict):
            arguments = None
        name, failed = step["call"]["name"], step["result"]["is_error"]
        calls.append(Call(name, arguments, failed))
    return calls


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


def passed_right_arguments(
    case: Case,
    calls: Sequence[Call],
    schemas: dict[str, dict[str, Any]],
    folder: str | None,
) -> bool | None:
    """Whether some call to an accepted tool had the case's arguments.

    None if the case expects no call, or the agent never called an accepted tool,
    since tool choice already fails it for that.
    """
    if case.expected_tool is None or case.missing:
        return None
    accepted = (case.expected_tool, *case.also_accept)
    tried = [call for call in calls if call.name in accepted]
    if not tried:
        return None
    return any(
        _same_arguments(case.arguments, call.arguments, schemas.get(call.name), folder)
        for call in tried
    )


def made_no_repeat_calls(calls: Sequence[Call], folder: str | None) -> bool | None:
    """Whether no call repeated one that had already worked. None if there were none.

    Retrying a failed call is recovery, not waste. Repeats with another tool's call
    in between are allowed, since that call may have changed the answer, as when
    reading a file again after editing it. So some waste goes uncounted.
    """
    if not calls:
        return None
    worked: set[tuple[str, str]] = set()
    for call in calls:
        key = (call.name, _canonical(call.arguments, folder))
        if key in worked:
            return False
        if not call.failed:
            if any(name != call.name for name, _ in worked):
                worked = set()
            worked.add(key)
    return True


def handled_errors(
    calls: Sequence[Call], answered: bool, folder: str | None
) -> bool | None:
    """Whether the agent moved on from failed calls. None if no call failed.

    It fails by retrying the same failing call over and over, or by never answering.
    Whether its answer admits the failure is for the judge to say.
    """
    failed = [call for call in calls if call.failed]
    if not failed:
        return None
    if not answered:
        return False
    tries = Counter((call.name, _canonical(call.arguments, folder)) for call in failed)
    return max(tries.values()) <= MAX_SAME_FAILURES


def _same_arguments(
    expected: dict[str, Any],
    actual: dict[str, Any] | None,
    schema: dict[str, Any] | None,
    folder: str | None,
) -> bool:
    if actual is None:
        return False
    properties = (schema or {}).get("properties", {})
    for name in expected.keys() | actual.keys():
        if name not in actual:
            return False
        if name in expected:
            wanted = expected[name]
        elif "default" in properties.get(name, {}):
            # Spelling out a default changes nothing, but any other extra might.
            wanted = properties[name]["default"]
        else:
            return False
        if _canonical(wanted, folder) != _canonical(actual[name], folder):
            return False
    return True


def _canonical(value: Any, folder: str | None) -> str:
    # As JSON, so that true and 1 differ, as they do to the server.
    return json.dumps(_normalize(value, folder), sort_keys=True)


def _normalize(value: Any, folder: str | None) -> Any:
    if isinstance(value, dict):
        return {key: _normalize(item, folder) for key, item in value.items()}
    if isinstance(value, list):
        # Order rarely matters in arguments, such as the paths of files to read.
        items = [_normalize(item, folder) for item in value]
        return sorted(items, key=lambda item: json.dumps(item, sort_keys=True))
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str):
        return _relative_path(value, folder)
    return value


def _relative_path(text: str, folder: str | None) -> str:
    """Write a path in the run's folder the way cases do: relative, with slashes."""
    if folder:
        root = folder.replace("\\", "/").rstrip("/")
        slashed = text.replace("\\", "/")
        # Windows ignores case in paths.
        if slashed.casefold() == root.casefold():
            return "."
        if slashed.casefold().startswith(root.casefold() + "/"):
            return slashed[len(root) + 1 :].rstrip("/") or "."
    return text.removeprefix("./")
