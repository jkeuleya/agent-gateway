"""A scripted LLM, so tests run without network or API key.

A scripted event that is an exception is raised instead of yielded.
"""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

from agent.llm import Message, ToolResult, ToolSpec, TurnEvent


@dataclass
class FakeConversation:
    turns: list[list[TurnEvent | Exception]]
    messages: Sequence[Message]
    tools: Sequence[ToolSpec]
    tool_results: list[list[ToolResult]] = field(default_factory=list)

    async def turn(self) -> AsyncIterator[TurnEvent]:
        for event in self.turns.pop(0):
            if isinstance(event, Exception):
                raise event
            yield event

    def add_tool_results(self, results: Sequence[ToolResult]) -> None:
        self.tool_results.append(list(results))


@dataclass
class FakeLLM:
    """Plays back `turns` in order: one list of events per LLM turn."""

    turns: list[list[TurnEvent | Exception]]
    conversation: FakeConversation | None = None

    def start(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> FakeConversation:
        self.conversation = FakeConversation(self.turns, messages, tools)
        return self.conversation
