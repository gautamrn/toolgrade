"""Generate test cases from a server's tool schemas."""

import json
import os
from collections.abc import Callable, Sequence

from mcp import Tool
from openai import OpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

from toolgrade.cases import Case, CaseError, case_problems

DEFAULT_MODEL = "gpt-6-luna"
MAX_OUTPUT_TOKENS = 4000

INSTRUCTIONS = """\
You write test cases that check whether an AI agent picks the right tool and uses
it correctly. You are given a target tool, and the other tools the agent could
pick instead, as JSON.

Write one realistic request that a user would make, which the target tool can fulfil:
- Sound like a person who doesn't know which tools exist. Never refer to the
  tool, its name, or its argument names.
- State every value the agent needs, so that only one set of arguments is right.
- Make the target tool the only right choice. Compare it with the other tools and
  include a detail that only the target tool satisfies.

Then give the exact arguments for that request as a JSON object. Use only
arguments from the schema, and leave out optional ones the request doesn't need.

Leave also_accept empty unless another tool does the same job so closely that no
request could tell them apart. Then list that tool's exact name.
"""

# Writes a case for the first tool, given all of the server's tools.
CaseWriter = Callable[[Tool, Sequence[Tool]], Case]


class GenerateError(Exception):
    """Cases could not be generated at all."""


class _WrittenCase(BaseModel):
    intent: str
    arguments_json: str
    also_accept: list[str]


def generate_cases(
    tools: Sequence[Tool], write_case: CaseWriter
) -> tuple[list[Case], list[str]]:
    """Write one case per tool. Returns the valid cases and why others were skipped."""
    cases: list[Case] = []
    skipped: list[str] = []
    for tool in tools:
        try:
            case = write_case(tool, tools)
        except CaseError as error:
            skipped.append(f"{tool.name}: {error}")
            continue
        problems = case_problems(case, tools)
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

    def write_case(tool: Tool, tools: Sequence[Tool]) -> Case:
        try:
            response = client.responses.parse(
                model=model,
                instructions=INSTRUCTIONS,
                input=_describe(tool, tools),
                text_format=_WrittenCase,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        except OpenAIError as error:
            raise GenerateError(f"OpenAI request failed: {error}") from error
        except ValidationError as error:
            raise CaseError("the model's reply was incomplete") from error
        return _to_case(tool.name, response.output_parsed)

    return write_case


def _describe(tool: Tool, tools: Sequence[Tool]) -> str:
    return json.dumps(
        {
            "target_tool": {
                "name": tool.name,
                "description": tool.description,
                "input_schema": tool.input_schema,
            },
            "other_tools": [
                {"name": other.name, "description": other.description}
                for other in tools
                if other.name != tool.name
            ],
        }
    )


def _to_case(tool_name: str, written: _WrittenCase | None) -> Case:
    if written is None:
        raise CaseError("the model didn't write a case")
    try:
        arguments = json.loads(written.arguments_json)
    except json.JSONDecodeError as error:
        raise CaseError("the model's arguments were not valid JSON") from error
    if not isinstance(arguments, dict):
        raise CaseError("the model's arguments were not a JSON object")
    return Case(written.intent, tool_name, arguments, tuple(written.also_accept))
