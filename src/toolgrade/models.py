"""Talk to the model being tested. Only this file knows about OpenAI's format."""

import os
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any

from mcp import Tool
from openai import AsyncOpenAI, OpenAIError

# Kept plain on purpose: advice on using tools well would hide a server's flaws.
INSTRUCTIONS = "You are a helpful assistant."
MAX_OUTPUT_TOKENS = 4000


class ModelError(Exception):
    """The model could not be reached or gave no usable reply."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    # The JSON exactly as the model wrote it, which may not be valid.
    arguments: str


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    text: str
    is_error: bool = False
    # Images as data URLs.
    images: tuple[str, ...] = ()


@dataclass(frozen=True)
class Reply:
    text: str
    calls: tuple[ToolCall, ...] = ()


# Sends the user's request, or the results of the last calls, and returns the reply.
# It remembers the conversation, so each case needs a new one.
Model = Callable[[str | Sequence[ToolResult]], Awaitable[Reply]]


def openai_model(name: str, tools: Sequence[Tool]) -> Model:
    """Start a conversation with an OpenAI model that can ask for these tools."""
    if not os.environ.get("OPENAI_API_KEY"):
        raise ModelError("OPENAI_API_KEY is not set; add it to a .env file")
    client = AsyncOpenAI(timeout=60)
    functions = [
        {
            "type": "function",
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.input_schema,
            "strict": False,
        }
        for tool in tools
    ]
    history: list[Any] = []

    async def send(message: str | Sequence[ToolResult]) -> Reply:
        if isinstance(message, str):
            history.append({"role": "user", "content": message})
        else:
            history.extend(_to_openai(result) for result in message)
        try:
            response = await client.responses.create(
                model=name,
                instructions=INSTRUCTIONS,
                input=history,
                tools=functions,
                max_output_tokens=MAX_OUTPUT_TOKENS,
            )
        except OpenAIError as error:
            raise ModelError(f"OpenAI request failed: {error}") from error
        if response.status != "completed":
            raise ModelError(f"the model's reply was {response.status}")
        history.extend(response.output)
        calls = tuple(
            ToolCall(item.call_id, item.name, item.arguments)
            for item in response.output
            if item.type == "function_call"
        )
        return Reply(response.output_text, calls)

    return send


def _to_openai(result: ToolResult) -> dict[str, Any]:
    output: list[dict[str, Any]] = [{"type": "input_text", "text": result.text}]
    output += [{"type": "input_image", "image_url": url} for url in result.images]
    return {
        "type": "function_call_output",
        "call_id": result.call_id,
        "output": output if result.images else result.text,
    }
