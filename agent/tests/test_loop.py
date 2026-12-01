from collections.abc import Sequence

import pytest
from fakes import FakeLLM

from agent.llm import TextChunk, ToolCall, ToolResult, Usage
from agent.loop import TurnLimitExceeded, run_agent


class RecordingIO:
    """Collects the answer and answers every tool call with a fixed output."""

    def __init__(self) -> None:
        self.text = ""
        self.calls: list[ToolCall] = []

    async def send_text(self, text: str) -> None:
        self.text += text

    async def run_tools(self, calls: Sequence[ToolCall]) -> list[ToolResult]:
        self.calls.extend(calls)
        return [ToolResult(call_id=c.id, content='"sunny"') for c in calls]


WEATHER_CALL = ToolCall(id="c1", name="weather", arguments={"city": "Paris"})


async def test_text_only_answer() -> None:
    llm = FakeLLM([[TextChunk("Hel"), TextChunk("lo"), Usage(10, 2)]])
    io = RecordingIO()

    usage = await run_agent(llm.start([], []), io, max_turns=3)

    assert io.text == "Hello"
    assert io.calls == []
    assert usage == Usage(10, 2)


async def test_tool_call_then_answer() -> None:
    llm = FakeLLM(
        [
            [WEATHER_CALL, Usage(10, 5)],
            [TextChunk("It is sunny."), Usage(20, 4)],
        ]
    )
    io = RecordingIO()

    usage = await run_agent(llm.start([], []), io, max_turns=3)

    assert io.calls == [WEATHER_CALL]
    assert llm.conversation.tool_results == [[ToolResult("c1", '"sunny"')]]
    assert io.text == "It is sunny."
    assert usage == Usage(30, 9)


async def test_turn_limit() -> None:
    llm = FakeLLM([[WEATHER_CALL], [WEATHER_CALL]])

    with pytest.raises(TurnLimitExceeded):
        await run_agent(llm.start([], []), RecordingIO(), max_turns=2)


async def test_logs_each_turn(caplog: pytest.LogCaptureFixture) -> None:
    llm = FakeLLM([[WEATHER_CALL], [TextChunk("Sunny.")]])
    caplog.set_level("INFO", logger="agent.loop")

    await run_agent(llm.start([], []), RecordingIO(), max_turns=3)

    assert caplog.messages == [
        "turn 1/3: asking the LLM",
        "turn 1: LLM wants 1 tool call(s): weather",
        "turn 1: got 1 tool result(s), 0 failed",
        "turn 2/3: asking the LLM",
        "turn 2: final answer, no tool calls",
    ]
