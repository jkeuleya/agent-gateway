"""Tests for the Claude adapter, against a fake Anthropic client (no network)."""

from types import SimpleNamespace as NS
from typing import Any

import anthropic
import httpx2
import pytest

from agent.claude import MAX_ATTEMPTS, ClaudeLLM
from agent.llm import (
    LLMError,
    Message,
    TextChunk,
    ToolCall,
    ToolResult,
    ToolSpec,
    TurnEvent,
    Usage,
)

WEATHER = ToolSpec("weather", "Current weather", {"type": "object"})


def text(value: str) -> NS:
    return NS(type="text", text=value)


def tool_use(id: str, input: Any) -> NS:
    return NS(type="tool_use", id=id, name="weather", input=input)


def response(content: list[NS], stop_reason: str = "end_turn") -> NS:
    return NS(
        content=content,
        stop_reason=stop_reason,
        usage=NS(input_tokens=10, output_tokens=5),
    )


class FakeStream:
    """Plays one scripted reply: stream events, then the final message.

    `reply` is either a response (its text blocks become text events) or an
    exception, raised while iterating like the SDK does.
    """

    def __init__(self, reply: NS | Exception) -> None:
        self._reply = reply

    async def __aenter__(self) -> "FakeStream":
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def __aiter__(self):
        if isinstance(self._reply, Exception):
            raise self._reply
        for block in self._reply.content:
            if block.type == "text":
                yield block

    async def get_final_message(self) -> NS:
        return self._reply


class FakeClient:
    """Mimics `AsyncAnthropic.messages.stream` and records every request."""

    def __init__(self, replies: list[NS | Exception]) -> None:
        self._replies = replies
        self.requests: list[dict[str, Any]] = []
        self.messages = self

    def stream(self, **request: Any) -> FakeStream:
        self.requests.append({**request, "messages": list(request["messages"])})
        return FakeStream(self._replies.pop(0))


async def collect(conversation) -> list[TurnEvent]:
    return [event async for event in conversation.turn()]


def start(client: FakeClient, tools: tuple[ToolSpec, ...] = (WEATHER,)):
    llm = ClaudeLLM(client, model="test-model")
    return llm.start([Message("user", "Weather in Paris?")], tools)


async def test_text_answer() -> None:
    client = FakeClient([response([text("Sun"), text("ny.")])])

    events = await collect(start(client))

    assert events == [TextChunk("Sun"), TextChunk("ny."), Usage(10, 5)]
    (request,) = client.requests
    assert request["model"] == "test-model"
    assert request["messages"] == [{"role": "user", "content": "Weather in Paris?"}]
    assert request["tools"] == [
        {
            "name": "weather",
            "description": "Current weather",
            "input_schema": {"type": "object"},
            "eager_input_streaming": True,
        }
    ]


async def test_no_tools_param_without_tools() -> None:
    client = FakeClient([response([text("Hi")])])

    await collect(start(client, tools=()))

    assert "tools" not in client.requests[0]


async def test_tool_call_round_trip() -> None:
    first = response([tool_use("t1", {"city": "Paris"})], "tool_use")
    client = FakeClient([first, response([text("Sunny.")])])
    conversation = start(client)

    assert await collect(conversation) == [
        Usage(10, 5),
        ToolCall("t1", "weather", {"city": "Paris"}),
    ]
    conversation.add_tool_results([ToolResult("t1", '"sunny"')])
    await collect(conversation)

    history = client.requests[1]["messages"]
    # The assistant content goes back unchanged (this keeps thinking blocks).
    assert history[1] == {"role": "assistant", "content": first.content}
    assert history[2] == {
        "role": "user",
        "content": [
            {
                "type": "tool_result",
                "tool_use_id": "t1",
                "content": '"sunny"',
                "is_error": False,
            }
        ],
    }


async def test_invalid_tool_input_is_sent_back_as_error() -> None:
    client = FakeClient(
        [
            response([tool_use("t1", "not an object")], "tool_use"),
            response([text("Sorry.")]),
        ]
    )

    events = await collect(start(client))

    assert events == [Usage(10, 5), TextChunk("Sorry."), Usage(10, 5)]
    (result,) = client.requests[1]["messages"][2]["content"]
    assert result["tool_use_id"] == "t1"
    assert result["is_error"] is True
    assert "INVALID_JSON" in result["content"]


async def test_unparseable_tool_input_retries_the_turn() -> None:
    client = FakeClient([ValueError("bad json"), response([text("Ok.")])])

    events = await collect(start(client))

    assert events == [TextChunk("Ok."), Usage(10, 5)]
    assert client.requests[0]["messages"] == client.requests[1]["messages"]


async def test_gives_up_after_max_attempts() -> None:
    client = FakeClient([ValueError("bad json")] * MAX_ATTEMPTS)

    with pytest.raises(LLMError):
        await collect(start(client))


async def test_refusal_runs_no_tools() -> None:
    client = FakeClient([response([tool_use("t1", {"city": "Pa"})], "refusal")])

    assert await collect(start(client)) == [Usage(10, 5)]


async def test_truncated_tool_input_is_an_error() -> None:
    client = FakeClient([response([tool_use("t1", {"city": "Pa"})], "max_tokens")])

    with pytest.raises(LLMError, match="max_tokens"):
        await collect(start(client))


async def test_api_error_becomes_llm_error() -> None:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    client = FakeClient([anthropic.APIConnectionError(request=request)])

    with pytest.raises(LLMError, match="Claude API error"):
        await collect(start(client))
