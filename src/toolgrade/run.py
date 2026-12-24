"""Let a model attempt a request with a server's tools."""

import json
import time
from collections.abc import Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import TextIO

import httpx2
from mcp import Client, MCPError, StdioServerParameters, Tool
from mcp.shared.exceptions import ConnectionClosedError

from toolgrade.connect import ConnectError, Server, connect
from toolgrade.models import Model, ModelError, ToolCall, ToolResult
from toolgrade.sandbox import SandboxError, fresh_copy
from toolgrade.trace import Round, Run, Step

# Each round is a paid request, so a confused model can't be left to go on forever.
MAX_ROUNDS = 10


async def run_request(
    request: str,
    server: Server,
    folder: Path | None,
    start_model: Callable[[Sequence[Tool]], Model],
    timeout: float,
    run: Run,
    log: TextIO | None = None,
) -> None:
    """Attempt one request, recording it in `run` as it goes.

    The server works in a fresh copy of `folder`.
    """
    if folder and not isinstance(server, StdioServerParameters):
        raise SandboxError("--files only works with a server that ToolGrade starts")
    with fresh_copy(folder) if folder else nullcontext() as copy:
        if copy and isinstance(server, StdioServerParameters):
            server = server.model_copy(update={"cwd": str(copy)})
            run.folder = str(copy)
        async with connect(server, timeout, log) as (client, tools):
            run.server = f"{client.server_info.name} {client.server_info.version}".strip()
            run.tools = [
                {
                    "name": tool.name,
                    "description": tool.description,
                    "input_schema": tool.input_schema,
                }
                for tool in tools
            ]
            await agent_loop(request, client, start_model(tools), timeout, run)


async def agent_loop(
    request: str, client: Client, model: Model, timeout: float, run: Run
) -> None:
    """Make the calls the model asks for until it answers without asking for one."""
    message: str | list[ToolResult] = request
    for _ in range(MAX_ROUNDS):
        start = time.perf_counter()
        reply = await model(message)
        round_ = Round(reply, time.perf_counter() - start)
        run.rounds.append(round_)
        if reply.cut_off:
            raise ModelError("the model's reply was too long and got cut off")
        if not reply.calls:
            run.answer = reply.text
            return
        message = []
        for call in reply.calls:
            start = time.perf_counter()
            result = await _call_tool(client, call, timeout)
            round_.steps.append(Step(call, result, time.perf_counter() - start))
            message.append(result)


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
