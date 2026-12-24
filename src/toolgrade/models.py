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

# Dollars per million tokens: new input, repeated (cached) input, saving input to the
# cache, and output. From https://developers.openai.com/api/docs/pricing on 2026-12-24.
PRICES = {
    "gpt-6-luna": (0.10, 0.01, 0.125, 0.50),
    "gpt-6.1-terra": (1.00, 0.05, 1.25, 5.00),
    "gpt-6.2-sol": (2.00, 0.10, 2.50, 10.00),
    "gpt-6.3-astra": (8.00, 0.40, 10.00, 40.00),
}
# A request with more input than this costs 2x for input and 1.5x for output.
LONG_INPUT = 272_000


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
class Usage:
    """The tokens in one request. The input includes the cached and saved tokens."""

    input_tokens: int = 0
    cached_tokens: int = 0
    cache_write_tokens: int = 0
    output_tokens: int = 0
    # In dollars, or None if we don't know the model's price.
    cost: float | None = None


@dataclass(frozen=True)
class Reply:
    text: str
    calls: tuple[ToolCall, ...] = ()
    usage: Usage = Usage()
    # The reply hit the length limit. It still has to be paid for.
    cut_off: bool = False


# Sends the user's request, or the results of the last calls, and returns the reply.
# It remembers the conversation, so each case needs a new one.
Model = Callable[[str | Sequence[ToolResult]], Awaitable[Reply]]


def openai_model(name: str, tools: Sequence[Tool]) -> Model:
    """Start a conversation with an OpenAI model that can ask for these tools."""
    if not os.environ.get("OPENAI_API_KEY"):
        raise ModelError("OPENAI_API_KEY is not set; add it to a .env file")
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
            # Closed after each request, so no connection outlives its run.
            async with AsyncOpenAI(timeout=60) as client:
                response = await client.responses.create(
                    model=name,
                    instructions=INSTRUCTIONS,
                    input=history,
                    tools=functions,
                    max_output_tokens=MAX_OUTPUT_TOKENS,
                )
        except OpenAIError as error:
            raise ModelError(f"OpenAI request failed: {error}") from error
        if response.status not in ("completed", "incomplete"):
            raise ModelError(f"the model's reply was {response.status}")
        history.extend(response.output)
        calls = tuple(
            ToolCall(item.call_id, item.name, item.arguments)
            for item in response.output
            if item.type == "function_call"
        )
        usage = to_usage(name, response.usage)
        cut_off = response.status == "incomplete"
        return Reply(response.output_text, calls, usage, cut_off)

    return send


def to_usage(model: str, usage: Any) -> Usage:
    """Count the tokens in an OpenAI response, and price them."""
    total = usage.input_tokens
    cached = usage.input_tokens_details.cached_tokens
    written = usage.input_tokens_details.cache_write_tokens
    output = usage.output_tokens
    cost = None
    if model in PRICES:
        new_price, cached_price, write_price, output_price = PRICES[model]
        input_cost = (
            (total - cached - written) * new_price
            + cached * cached_price
            + written * write_price
        )
        output_cost = output * output_price
        if total > LONG_INPUT:
            input_cost, output_cost = input_cost * 2, output_cost * 1.5
        cost = (input_cost + output_cost) / 1_000_000
    return Usage(total, cached, written, output, cost)


def _to_openai(result: ToolResult) -> dict[str, Any]:
    output: list[dict[str, Any]] = [{"type": "input_text", "text": result.text}]
    output += [{"type": "input_image", "image_url": url} for url in result.images]
    return {
        "type": "function_call_output",
        "call_id": result.call_id,
        "output": output if result.images else result.text,
    }
