"""The agent loop: let the LLM answer, run the tools it asks for, repeat."""

from collections.abc import Sequence
from typing import Protocol

from agent.llm import Conversation, TextChunk, ToolCall, ToolResult, Usage


class RunIO(Protocol):
    """How the loop talks to the outside world (the gateway, in production)."""

    async def send_text(self, text: str) -> None:
        """Forward a piece of the answer."""
        ...

    async def run_tools(self, calls: Sequence[ToolCall]) -> list[ToolResult]:
        """Have the tools executed and return one result per call."""
        ...


class TurnLimitExceeded(Exception):
    """The LLM kept asking for tools past the allowed number of turns."""

    def __init__(self, max_turns: int) -> None:
        super().__init__(f"no final answer after {max_turns} turns")
        self.max_turns = max_turns


async def run_agent(conversation: Conversation, io: RunIO, max_turns: int) -> Usage:
    """Drive the conversation until the LLM answers without calling tools."""
    usage = Usage()
    for _ in range(max_turns):
        calls: list[ToolCall] = []
        async for event in conversation.turn():
            match event:
                case TextChunk(text=text):
                    await io.send_text(text)
                case ToolCall():
                    calls.append(event)
                case Usage():
                    usage += event
        if not calls:
            return usage
        results = await io.run_tools(calls)
        conversation.add_tool_results(results)
    raise TurnLimitExceeded(max_turns)
