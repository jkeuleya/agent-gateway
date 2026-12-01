"""Test doubles, so tests run without network, API key or model download.

`FakeLLM`: a scripted event that is an exception is raised instead of yielded.
"""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field

from agent.llm import Message, ToolResult, ToolSpec, TurnEvent
from agent.rag.chunking import Chunk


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


class FakeEmbedder:
    """Embeds text as keyword counts: (cats, dogs, 1). Deterministic, instant."""

    dimension = 3

    def embed_passages(self, texts: Sequence[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        words = text.lower()
        return [float(words.count("cat")), float(words.count("dog")), 1.0]


class FakeRetriever:
    """Returns `chunks` for every query, or raises `error`; records queries."""

    def __init__(self, chunks: Sequence[Chunk] = (), error: Exception | None = None):
        self.chunks = list(chunks)
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str) -> list[Chunk]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return self.chunks
