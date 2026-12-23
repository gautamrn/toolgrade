"""Generate test cases from a server's tool schemas."""

import json
import os
from collections.abc import Callable, Iterable

from mcp import Tool
from openai import OpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

from toolgrade.cases import Case, CaseError, argument_problems

DEFAULT_MODEL = "gpt-6-luna"
MAX_OUTPUT_TOKENS = 4000

INSTRUCTIONS = """\
You write test cases that check whether an AI agent can use a tool correctly.
You are given one tool's name, description, and input schema as JSON.

Write one realistic request that a user would make, which this tool can fulfil:
- Sound like a person who doesn't know which tools exist. Never refer to the
  tool, its name, or its argument names.
- State every value the agent needs, so that only one set of arguments is right.

Then give the exact arguments for that request as a JSON object. Use only
arguments from the schema, and leave out optional ones the request doesn't need.
"""

CaseWriter = Callable[[Tool], Case]


class GenerateError(Exception):
    """Cases could not be generated at all."""


class _WrittenCase(BaseModel):
    intent: str
    arguments_json: str


def generate_cases(
    tools: Iterable[Tool], write_case: CaseWriter
) -> tuple[list[Case], list[str]]:
    """Write one case per tool. Returns the valid cases and why others were skipped."""
    cases: list[Case] = []
    skipped: list[str] = []
    for tool in tools:
        try:
            case = write_case(tool)
        except CaseError as error:
            skipped.append(f"{tool.name}: {error}")
            continue
        problems = argument_problems(case.arguments, tool.input_schema)
        if problems:
            skipped.append(f"{tool.name}: {'; '.join(problems)}")
        else:
            cases.append(case)
    return cases, skipped


def openai_case_writer(model: str) -> CaseWriter:
    """Return a writer that asks an OpenAI model for each case."""
    if not os.environ.get("OPENAI_API_KEY"):
        raise GenerateError("OPENAI_API_KEY is not set; add it to a .env file")
    client = OpenAI(timeout=60)

    def write_case(tool: Tool) -> Case:
        details = {
            "name": tool.name,
            "description": tool.description,
            "input_schema": tool.input_schema,
        }
        try:
            response = client.responses.parse(
                model=model,
                instructions=INSTRUCTIONS,
                input=json.dumps(details),
                text_format=_WrittenCase,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        except OpenAIError as error:
            raise GenerateError(f"OpenAI request failed: {error}") from error
        except ValidationError as error:
            raise CaseError("the model's reply was incomplete") from error
        return _to_case(tool.name, response.output_parsed)

    return write_case


def _to_case(tool_name: str, written: _WrittenCase | None) -> Case:
    if written is None:
        raise CaseError("the model didn't write a case")
    try:
        arguments = json.loads(written.arguments_json)
    except json.JSONDecodeError as error:
        raise CaseError("the model's arguments were not valid JSON") from error
    if not isinstance(arguments, dict):
        raise CaseError("the model's arguments were not a JSON object")
    return Case(written.intent, tool_name, arguments)
