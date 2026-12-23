"""Read test cases from YAML and check them against a server's tools."""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from jsonschema import SchemaError
from jsonschema.validators import validator_for
from mcp import Tool

from toolgrade.introspect import required_args

KINDS = ("normal", "boundary", "missing_info", "no_tool")
FIELDS = {"kind", "intent", "expected_tool", "arguments", "also_accept", "missing"}


class CaseError(Exception):
    """A case file could not be read or has the wrong structure."""


@dataclass(frozen=True)
class Case:
    intent: str
    # None for a no_tool case, where the agent should say it can't, and call nothing.
    expected_tool: str | None
    arguments: dict[str, Any]
    # Other tools that are equally right for this intent, with the same arguments.
    also_accept: tuple[str, ...] = ()
    kind: str = "normal"
    # Required arguments the user left out. The agent should ask, not call the tool.
    missing: tuple[str, ...] = ()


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
    cases = []
    for number, item in enumerate(data, start=1):
        try:
            cases.append(_parse_case(item))
        except CaseError as error:
            raise CaseError(f"case {number}: {error}") from error
    return cases


def save_cases(cases: Sequence[Case], path: Path) -> None:
    """Write cases to a new YAML file. Raises CaseError if it already exists."""
    text = "\n".join(
        yaml.safe_dump([_to_item(case)], sort_keys=False, allow_unicode=True)
        for case in cases
    )
    try:
        with path.open("x", encoding="utf-8") as file:
            file.write(text)
    except OSError as error:
        raise CaseError(f"could not write '{path}': {error.strerror}") from error


def find_problems(cases: Sequence[Case], tools: Iterable[Tool]) -> list[str]:
    """Describe every way the cases disagree with the server's schemas."""
    tools = list(tools)
    return [
        f"case {number}: {problem}"
        for number, case in enumerate(cases, start=1)
        for problem in case_problems(case, tools)
    ]


def case_problems(case: Case, tools: Iterable[Tool]) -> list[str]:
    """Describe every way one case disagrees with the server's schemas."""
    if case.expected_tool is None:
        return []
    schemas = {tool.name: tool.input_schema for tool in tools}
    problems = []
    for name in (case.expected_tool, *case.also_accept):
        if name not in schemas:
            problems.append(f"the server has no tool named '{name}'")
            continue
        prefix = "" if name == case.expected_tool else f"also_accept '{name}': "
        found = _argument_problems(case, schemas[name])
        problems += [prefix + problem for problem in found]
    return problems


def _parse_case(item: Any) -> Case:
    if not isinstance(item, dict):
        raise CaseError("must be a set of fields")
    unknown = [str(field) for field in item if field not in FIELDS]
    if unknown:
        raise CaseError(f"unknown field '{unknown[0]}'")
    kind = item.get("kind", "normal")
    if kind not in KINDS:
        raise CaseError(f"'kind' must be one of: {', '.join(KINDS)}")
    _require_text(item, "intent")
    if kind == "no_tool":
        extra = [field for field in item if field not in ("kind", "intent")]
        if extra:
            raise CaseError(f"a no_tool case can't have '{extra[0]}'")
        return Case(item["intent"], None, {}, kind=kind)

    _require_text(item, "expected_tool")
    arguments = item.get("arguments", {})
    if not isinstance(arguments, dict):
        raise CaseError("'arguments' must be names and values")
    missing = _parse_names(item, "missing")
    if bool(missing) != (kind == "missing_info"):
        raise CaseError("'missing' must be used with 'kind: missing_info'")
    return Case(
        intent=item["intent"],
        expected_tool=item["expected_tool"],
        arguments=arguments,
        also_accept=_parse_names(item, "also_accept"),
        kind=kind,
        missing=missing,
    )


def _require_text(item: dict, field: str) -> None:
    value = item.get(field)
    if not isinstance(value, str) or not value.strip():
        raise CaseError(f"'{field}' must be text")


def _parse_names(item: dict, field: str) -> tuple[str, ...]:
    names = item.get(field, [])
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise CaseError(f"'{field}' must be a list of names")
    return tuple(names)


def _to_item(case: Case) -> dict[str, Any]:
    if case.expected_tool is None:
        return {"kind": case.kind, "intent": case.intent}
    item: dict[str, Any] = {
        "kind": case.kind,
        "intent": case.intent,
        "expected_tool": case.expected_tool,
        "arguments": case.arguments,
    }
    if case.also_accept:
        item["also_accept"] = list(case.also_accept)
    if case.missing:
        item["missing"] = list(case.missing)
    return item


def _argument_problems(case: Case, schema: dict[str, Any]) -> list[str]:
    validator = validator_for(schema)
    try:
        validator.check_schema(schema)
    except SchemaError as error:
        return [f"the server's schema is invalid: {error.message}"]

    # JSON Schema allows extra arguments by default, but here they are likely typos.
    known = schema.get("properties", {})
    problems = [f"unknown argument '{n}'" for n in case.arguments if n not in known]

    required = required_args(schema)
    for name in case.missing:
        if name not in required:
            problems.append(f"'{name}' is marked missing but isn't required")
        if name in case.arguments:
            problems.append(f"'{name}' is marked missing but has a value")
    if case.missing:
        still_required = [name for name in required if name not in case.missing]
        schema = {**schema, "required": still_required}

    for error in validator(schema).iter_errors(case.arguments):
        location = ".".join(str(part) for part in error.absolute_path)
        problems.append(f"{location}: {error.message}" if location else error.message)
    return problems
