"""Decide which test cases a server needs, using only its schemas."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from mcp import Tool

from toolgrade.introspect import is_deprecated, required_args

# Some libraries add these limits to every integer, so they aren't real boundaries.
MAX_SAFE_INTEGER = 2**53 - 1

# What the requests that no tool can fulfil are about.
NO_TOOL_TOPICS = ("an action", "a piece of information")


@dataclass(frozen=True)
class CasePlan:
    # None for a no_tool case.
    tool: Tool | None
    kind: str = "normal"
    # The argument that a boundary or missing_info case is about.
    argument: str | None = None
    # The exact value that a boundary case must use.
    value: float | None = None
    # What a no_tool case asks for.
    topic: str | None = None


def plan_cases(tools: Iterable[Tool]) -> list[CasePlan]:
    """Plan the cases for each tool, then requests that no tool can fulfil.

    Deprecated tools get no cases, because they are never the best choice.
    """
    plans = []
    for tool in tools:
        if is_deprecated(tool):
            continue
        plans.append(CasePlan(tool))
        for argument, value in _number_limits(tool.input_schema):
            plans.append(CasePlan(tool, "boundary", argument, value))
        required = required_args(tool.input_schema)
        if required:
            plans.append(CasePlan(tool, "missing_info", required[0]))
    plans += [CasePlan(None, "no_tool", topic=topic) for topic in NO_TOOL_TOPICS]
    return plans


def _number_limits(schema: dict[str, Any]) -> list[tuple[str, float]]:
    properties = schema.get("properties")
    if not isinstance(properties, dict):
        return []
    limits = []
    for name, details in properties.items():
        if not isinstance(details, dict):
            continue
        if details.get("type") not in ("integer", "number"):
            continue
        for value in dict.fromkeys([details.get("minimum"), details.get("maximum")]):
            if isinstance(value, int | float) and abs(value) < MAX_SAFE_INTEGER:
                limits.append((name, value))
    return limits
