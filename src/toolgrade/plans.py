"""Decide which test cases a server needs, using only its schemas."""

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from mcp import Tool

from toolgrade.introspect import required_args

# Some libraries add these limits to every integer, so they aren't real boundaries.
MAX_SAFE_INTEGER = 2**53 - 1


@dataclass(frozen=True)
class CasePlan:
    tool: Tool
    kind: str = "normal"
    # The argument that a boundary or missing_info case is about.
    argument: str | None = None
    # The exact value that a boundary case must use.
    value: float | None = None


def plan_cases(tools: Iterable[Tool]) -> list[CasePlan]:
    """Plan a normal case per tool, one per number limit, and one missing value."""
    plans = []
    for tool in tools:
        plans.append(CasePlan(tool))
        for argument, value in _number_limits(tool.input_schema):
            plans.append(CasePlan(tool, "boundary", argument, value))
        required = required_args(tool.input_schema)
        if required:
            plans.append(CasePlan(tool, "missing_info", required[0]))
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
