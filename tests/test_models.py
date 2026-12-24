import asyncio
from types import SimpleNamespace

import pytest
from mcp import Tool

from toolgrade.models import ModelError, Reply, ToolCall, ToolResult, openai_model

LOOK = Tool(name="look", description="See a photo.", input_schema={"type": "object"})


@pytest.fixture
def openai(monkeypatch):
    """Replace OpenAI with prepared responses, and record each request's input."""
    fake = SimpleNamespace(responses=[], inputs=[], tools=None)

    async def create(**request):
        fake.inputs.append(list(request["input"]))
        fake.tools = request["tools"]
        return fake.responses.pop(0)

    client = SimpleNamespace(responses=SimpleNamespace(create=create))
    monkeypatch.setattr("toolgrade.models.AsyncOpenAI", lambda **options: client)
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    return fake


def response(*output, text="", status="completed"):
    return SimpleNamespace(output=list(output), output_text=text, status=status)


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

    assert first == Reply("", (ToolCall("id-1", "look", "{}"),))
    assert second == Reply("A cat.")
    assert openai.tools[0]["name"] == "look"
    question, call, result = openai.inputs[1]
    assert question == {"role": "user", "content": "What is in the photo?"}
    assert call is asked
    assert result["call_id"] == "id-1"
    assert result["output"][1]["image_url"] == "data:image/png;base64,AAAA"


def test_a_cut_off_reply_is_reported(openai):
    openai.responses = [response(status="incomplete")]

    with pytest.raises(ModelError, match="the model's reply was incomplete"):
        asyncio.run(openai_model("some-model", [LOOK])("Hi"))
