"""Generate test cases from a server's tool schemas."""

import json
import os
from collections.abc import Callable, Sequence

from mcp import Tool
from openai import OpenAI, OpenAIError
from pydantic import BaseModel, ValidationError

from toolgrade.cases import Case, CaseError, case_problems
from toolgrade.plans import CasePlan

DEFAULT_MODEL = "gpt-6-luna"
MAX_OUTPUT_TOKENS = 4000

INSTRUCTIONS = """\
You write test cases that check whether an AI agent picks the right tool and uses
it correctly. You are given every tool the agent can use, as JSON, then the target
tool and what the case must test.

Write one realistic request that a user would make, which the target tool can fulfil:
- Sound like a person who doesn't know which tools exist. Never refer to the
  tool, its name, or its argument names.
- State every value the agent needs, so that only one set of arguments is right.
  The agent can't see files or data that the request doesn't quote.
- Make the target tool the only right choice. Compare it with the other tools and
  their arguments, and include a detail that only the target tool satisfies.

Then give the exact arguments for that request as a JSON object. Use only
arguments from the schema, and leave out optional ones the request doesn't need.

Leave also_accept empty unless another tool does the same job so closely that no
request could tell them apart. Then list that tool's exact name.
"""

TASKS = {
    "normal": "Write an ordinary request.",
    "boundary": (
        "The request must need '{argument}' to be exactly {value}, which is the limit "
        "the tool allows. State that number in the request."
    ),
    "missing_info": (
        "The user forgets to give '{argument}', so a good agent has to ask for it. "
        "The user doesn't notice: they never say that something is missing, forgotten, "
        "or unclear, and never invite questions. Don't hint at the value, and don't "
        "let it be guessed or looked up. State every other required value. Leave "
        "'{argument}' out of the arguments and leave also_accept empty."
    ),
}

# Writes the planned case, given all of the server's tools.
CaseWriter = Callable[[CasePlan, Sequence[Tool]], Case]


class GenerateError(Exception):
    """Cases could not be generated at all."""


class _WrittenCase(BaseModel):
    intent: str
    arguments_json: str
    also_accept: list[str]


def generate_cases(
    plans: Sequence[CasePlan], tools: Sequence[Tool], write_case: CaseWriter
) -> tuple[list[Case], list[str]]:
    """Write each planned case. Returns the valid ones and why others were skipped."""
    cases: list[Case] = []
    skipped: list[str] = []
    for plan in plans:
        try:
            case = write_case(plan, tools)
            problems = case_problems(case, tools)
        except CaseError as error:
            problems = [str(error)]
        else:
            if plan.kind == "boundary" and (
                case.arguments.get(plan.argument) != plan.value
            ):
                problems.append(f"'{plan.argument}' should be {plan.value}")
        if problems:
            skipped.append(f"{plan.tool.name} ({plan.kind}): {'; '.join(problems)}")
        else:
            cases.append(case)
    return cases, skipped


def openai_case_writer(model: str) -> CaseWriter:
    """Return a writer that asks an OpenAI model for each case."""
    if not os.environ.get("OPENAI_API_KEY"):
        raise GenerateError("OPENAI_API_KEY is not set; add it to a .env file")
    client = OpenAI(timeout=60)

    def write_case(plan: CasePlan, tools: Sequence[Tool]) -> Case:
        try:
            response = client.responses.parse(
                model=model,
                instructions=INSTRUCTIONS,
                input=_describe(plan, tools),
                text_format=_WrittenCase,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        except OpenAIError as error:
            raise GenerateError(f"OpenAI request failed: {error}") from error
        except ValidationError as error:
            raise CaseError("the model's reply was incomplete") from error
        return _to_case(plan, response.output_parsed)

    return write_case


def _describe(plan: CasePlan, tools: Sequence[Tool]) -> str:
    # The tools come first because OpenAI charges less for a repeated beginning.
    catalog = [
        {
            "name": tool.name,
            "description": tool.description,
            "input_schema": tool.input_schema,
        }
        for tool in tools
    ]
    task = TASKS[plan.kind].format(argument=plan.argument, value=plan.value)
    return f"Tools: {json.dumps(catalog)}\n\nTarget tool: {plan.tool.name}\n{task}"


def _to_case(plan: CasePlan, written: _WrittenCase | None) -> Case:
    if written is None:
        raise CaseError("the model didn't write a case")
    try:
        arguments = json.loads(written.arguments_json)
    except json.JSONDecodeError as error:
        raise CaseError("the model's arguments were not valid JSON") from error
    if not isinstance(arguments, dict):
        raise CaseError("the model's arguments were not a JSON object")
    return Case(
        intent=written.intent,
        expected_tool=plan.tool.name,
        arguments=arguments,
        also_accept=tuple(written.also_accept),
        kind=plan.kind,
        missing=(plan.argument,) if plan.kind == "missing_info" else (),
    )
