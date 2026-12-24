"""Let a model attempt a request with a server's tools."""

import json
import textwrap
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path

import httpx2
from mcp import Client, MCPError, StdioServerParameters, Tool
from mcp.shared.exceptions import ConnectionClosedError

from toolgrade.connect import ConnectError, Server, connect
from toolgrade.models import Model, ToolCall, ToolResult
from toolgrade.sandbox import SandboxError, fresh_copy

# Each round is a paid request, so a confused model can't be left to go on forever.
MAX_ROUNDS = 10
MAX_SHOWN_LENGTH = 300


@dataclass(frozen=True)
class Step:
    """One tool call and what came back."""

    call: ToolCall
    result: ToolResult


@dataclass(frozen=True)
class Run:
    steps: tuple[Step, ...]
    # None if the model was still calling tools when it ran out of rounds.
    answer: str | None


async def run_request(
    request: str,
    server: Server,
    folder: Path | None,
    start_model: Callable[[Sequence[Tool]], Model],
    timeout: float,
) -> Run:
    """Attempt one request, with the server working in a fresh copy of `folder`."""
    if folder and not isinstance(server, StdioServerParameters):
        raise SandboxError("--files only works with a server that ToolGrade starts")
    with fresh_copy(folder) if folder else nullcontext() as copy:
        if copy and isinstance(server, StdioServerParameters):
            server = server.model_copy(update={"cwd": str(copy)})
        async with connect(server, timeout) as (client, tools):
            return await agent_loop(request, client, start_model(tools), timeout)


async def agent_loop(
    request: str, client: Client, model: Model, timeout: float
) -> Run:
    """Make the calls the model asks for until it answers without asking for one."""
    steps: list[Step] = []
    message: str | list[ToolResult] = request
    for _ in range(MAX_ROUNDS):
        reply = await model(message)
        if not reply.calls:
            return Run(tuple(steps), reply.text)
        message = []
        for call in reply.calls:
            result = await _call_tool(client, call, timeout)
            steps.append(Step(call, result))
            message.append(result)
    return Run(tuple(steps), None)


async def _call_tool(client: Client, call: ToolCall, timeout: float) -> ToolResult:
    """Make one call. The model is told about failures, so it can try to recover."""
    try:
        arguments = json.loads(call.arguments)
    except json.JSONDecodeError as error:
        return ToolResult(call.id, f"The arguments were not valid JSON: {error}", True)
    if not isinstance(arguments, dict):
        return ToolResult(call.id, "The arguments were not a JSON object", True)

    try:
        result = await client.call_tool(
            call.name, arguments, read_timeout_seconds=timeout
        )
    # A dead server isn't the model's fault, so it ends the run.
    except (ConnectionClosedError, httpx2.TransportError) as error:
        raise ConnectError(f"the server stopped during '{call.name}'") from error
    except MCPError as error:
        return ToolResult(call.id, str(error), True)

    texts: list[str] = []
    images: list[str] = []
    for block in result.content:
        if block.type == "text":
            texts.append(block.text)
        elif block.type == "image":
            images.append(f"data:{block.mime_type};base64,{block.data}")
        else:
            texts.append(block.model_dump_json(exclude_none=True))
    return ToolResult(call.id, "\n".join(texts), bool(result.is_error), tuple(images))


def format_run(run: Run) -> str:
    """Show each call, a short version of its result, and the final answer."""
    lines: list[str] = []
    for number, step in enumerate(run.steps, start=1):
        lines.append(f"{number}. {step.call.name} {step.call.arguments}")
        shown = step.result.text
        if len(shown) > MAX_SHOWN_LENGTH:
            shown = shown[:MAX_SHOWN_LENGTH] + "..."
        if step.result.images:
            shown = f"{shown}\n[{len(step.result.images)} image]".strip()
        if step.result.is_error:
            shown = f"ERROR: {shown}"
        lines.append(textwrap.indent(shown, "     "))
    if run.answer is None:
        lines.append(f"\nStopped after {MAX_ROUNDS} rounds without an answer")
    else:
        lines.append(f"\nAnswer: {run.answer}")
    lines.append(f"\nTool calls: {len(run.steps)}")
    return "\n".join(lines)
