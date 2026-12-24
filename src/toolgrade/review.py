"""Point out cases a person should look at before relying on them."""

import re
from collections.abc import Iterator, Sequence
from typing import Any

from toolgrade.cases import Case

MAX_VALUE_LENGTH = 60


def review_hints(cases: Sequence[Case]) -> list[str]:
    """List possible unfairness that schemas can't show. Hints can be wrong."""
    return [
        f"case {number}: {hint}"
        for number, case in enumerate(cases, start=1)
        for hint in _case_hints(case)
    ]


def _case_hints(case: Case) -> Iterator[str]:
    if case.expected_tool is None:
        yield "make sure that no tool, or mix of tools, can do this"
        return

    intent = _normalize(case.intent)
    if re.match(r"ask (for|the user)\b", intent):
        yield "the request sounds like instructions, not something a user would say"
    # A name like "add" is also an ordinary word, but "read_file" is a giveaway.
    if re.search(r"[^a-z]", case.expected_tool) and _normalize(
        case.expected_tool
    ) in intent:
        yield f"the request names the tool '{case.expected_tool}'"

    for path, value in _simple_values(case.arguments):
        if not _is_stated(value, intent):
            shown = repr(value)
            if len(shown) > MAX_VALUE_LENGTH:
                shown = shown[:MAX_VALUE_LENGTH] + "..."
            yield f"the request never says {path} = {shown}"


def _simple_values(value: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    """Walk nested arguments and yield each text or number with its location."""
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _simple_values(item, f"{path}.{key}" if path else str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _simple_values(item, f"{path}[{index}]")
    elif isinstance(value, str | int | float) and not isinstance(value, bool):
        yield path, value


def _is_stated(value: str | float, intent: str) -> bool:
    if isinstance(value, str):
        return _normalize(value) in intent
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    # Whole numbers only, so 5 doesn't match the 5 in 50.
    return re.search(rf"(?<![\w.]){re.escape(str(value))}(?!\w|\.\d)", intent) is not None


def _normalize(text: str) -> str:
    return " ".join(text.split()).casefold()
