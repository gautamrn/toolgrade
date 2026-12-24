import asyncio
from types import SimpleNamespace

import pytest
from mcp import Tool

from toolgrade.models import ModelError, ToolCall, ToolResult, openai_model

LOOK = Tool(name="look", description="See a photo.", input_schema={"type": "object"})


@pytest.fixture
def openai(monkeypatch):
    """Replace OpenAI with prepared responses, and record each request's input."""
    fake = SimpleNamespace(responses=[], inputs=[], tools=None, open=0)

    async def create(**request):
        fake.inputs.append(list(request["input"]))
        fake.tools = request["tools"]
        return fake.responses.pop(0)

    class Client:
        responses = SimpleNamespace(create=create)

        def __init__(self, **options):
            fake.open += 1

        async def __aenter__(self):
            return self

        async def __aexit__(self, *error):
            fake.open -= 1

    monkeypatch.setattr("toolgrade.models.AsyncOpenAI", Client)
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    yield fake
    assert fake.open == 0, "every connection must be closed"


def response(*output, text="", status="completed", tokens=(0, 0, 0, 0)):
    total, cached, written, output_tokens = tokens
    details = SimpleNamespace(cached_tokens=cached, cache_write_tokens=written)
    usage = SimpleNamespace(
        input_tokens=total, input_tokens_details=details, output_tokens=output_tokens
    )
    return SimpleNamespace(
        output=list(output), output_text=text, status=status, usage=usage
    )


def test_a_conversation_keeps_its_history_and_sends_images(openai):
    asked = SimpleNamespace(
        type="function_call", call_id="id-1", name="look", arguments="{}"
    )
    openai.responses = [response(asked), response(text="A cat.")]

    async def talk():
        send = openai_model("some-model", [LOOK])
        first = await send("What is in the photo?")
        photo = ToolResult("id-1", "", images=("data:image/png;base64,AAAA",))
        return first, await send([photo])

    first, second = asyncio.run(talk())

    assert first.calls == (ToolCall("id-1", "look", "{}"),)
    assert (second.text, second.calls) == ("A cat.", ())
    assert openai.tools[0]["name"] == "look"
    question, call, result = openai.inputs[1]
    assert question == {"role": "user", "content": "What is in the photo?"}
    assert call is asked
    assert result["call_id"] == "id-1"
    assert result["output"][1]["image_url"] == "data:image/png;base64,AAAA"


def test_a_cut_off_reply_still_counts_its_cost(openai):
    openai.responses = [response(status="incomplete", tokens=(0, 0, 0, 4000))]

    reply = asyncio.run(openai_model("gpt-6-luna", [LOOK])("Hi"))

    assert reply.cut_off
    assert reply.usage.cost == pytest.approx(0.002)


def test_a_failed_reply_is_reported(openai):
    openai.responses = [response(status="failed")]

    with pytest.raises(ModelError, match="the model's reply was failed"):
        asyncio.run(openai_model("some-model", [LOOK])("Hi"))


@pytest.mark.parametrize(
    ("model", "tokens", "cost"),
    [
        # 700 new at $0.10, 200 cached at $0.01, 100 saved at $0.125, 50 out at $0.50.
        ("gpt-6-luna", (1000, 200, 100, 50), 0.0001095),
        # 300,000 at $0.20, then 1,000 out at $0.75.
        ("gpt-6-luna", (300_000, 0, 0, 1000), 0.06075),
        ("a-new-model", (1000, 0, 0, 50), None),
    ],
)
def test_the_cost_follows_the_price_list(openai, model, tokens, cost):
    openai.responses = [response(text="Hi", tokens=tokens)]

    reply = asyncio.run(openai_model(model, [LOOK])("Hi"))

    assert reply.usage.input_tokens == tokens[0]
    assert reply.usage.cost == (cost if cost is None else pytest.approx(cost))
