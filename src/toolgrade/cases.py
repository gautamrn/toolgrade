"""Read test cases from YAML and check them against a server's tools."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import SchemaError
from jsonschema.validators import validator_for
from mcp import Tool

FIELDS = {"intent", "expected_tool", "arguments"}


class CaseError(Exception):
    """A case file could not be read or has the wrong structure."""


@dataclass(frozen=True)
class Case:
    intent: str
    expected_tool: str
    arguments: dict[str, Any]


def load_cases(path: Path) -> list[Case]:
    """Read cases from a YAML file. Raises CaseError if the file is malformed."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise CaseError(f"could not read '{path}': {error.strerror}") from error
    except (UnicodeDecodeError, yaml.YAMLError) as error:
        raise CaseError(f"'{path}' is not valid YAML: {error}") from error

    if not isinstance(data, list) or not data:
        raise CaseError(f"'{path}' must contain a list of cases")
    return [_parse_case(item, number) for number, item in enumerate(data, start=1)]


def find_problems(cases: Sequence[Case], tools: Iterable[Tool]) -> list[str]:
    """Describe every way the cases disagree with the server's schemas."""
    tools_by_name = {tool.name: tool for tool in tools}
    problems = []
    for number, case in enumerate(cases, start=1):
        tool = tools_by_name.get(case.expected_tool)
        if tool is None:
            found = [f"the server has no tool named '{case.expected_tool}'"]
        else:
            found = _argument_problems(case.arguments, tool.input_schema)
        problems += [f"case {number}: {problem}" for problem in found]
    return problems


def _parse_case(item: Any, number: int) -> Case:
    if not isinstance(item, dict):
        raise CaseError(f"case {number}: must be a set of fields")
    unknown = [str(field) for field in item if field not in FIELDS]
    if unknown:
        raise CaseError(f"case {number}: unknown field '{unknown[0]}'")
    for field in ("intent", "expected_tool"):
        value = item.get(field)
        if not isinstance(value, str) or not value.strip():
            raise CaseError(f"case {number}: '{field}' must be text")
    arguments = item.get("arguments", {})
    if not isinstance(arguments, dict):
        raise CaseError(f"case {number}: 'arguments' must be names and values")
    return Case(item["intent"], item["expected_tool"], arguments)


def _argument_problems(arguments: dict[str, Any], schema: dict[str, Any]) -> list[str]:
    # JSON Schema allows extra arguments by default, but here they are likely typos.
    known = schema.get("properties", {})
    problems = [f"unknown argument '{name}'" for name in arguments if name not in known]

    validator = validator_for(schema)
    try:
        validator.check_schema(schema)
    except SchemaError as error:
        return [f"the server's schema is invalid: {error.message}"]
    for error in validator(schema).iter_errors(arguments):
        location = ".".join(str(part) for part in error.absolute_path)
        problems.append(f"{location}: {error.message}" if location else error.message)
    return problems
