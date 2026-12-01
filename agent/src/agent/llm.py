"""Provider-neutral types and interfaces for talking to an LLM.

The agent loop only depends on this module. Each provider adapter (Claude,
or a fake in tests) implements `LLM` and `Conversation`, and keeps its own
provider-specific history so details like thinking blocks survive between
turns.
"""

from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol


@dataclass(frozen=True)
class Message:
    """One message of the conversation sent by the client."""

    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class ToolSpec:
    """A tool the LLM may call. The gateway decides which tools exist."""

    name: str
    description: str
    input_schema: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    """A request from the LLM to run one tool."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResult:
    """The outcome of one tool call, sent back to the LLM."""

    call_id: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class TextChunk:
    """A piece of the answer, streamed as soon as the LLM produces it."""

    text: str


@dataclass(frozen=True)
class Usage:
    """Token counts, summed over all LLM calls of a run."""

    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
        )


type TurnEvent = TextChunk | ToolCall | Usage


class LLMError(Exception):
    """The provider failed, or produced a turn the agent cannot use."""


class Conversation(Protocol):
    """One run's conversation with the LLM, across several turns."""

    def turn(self) -> AsyncIterator[TurnEvent]:
        """Ask the LLM for its next turn and stream what it produces."""
        ...

    def add_tool_results(self, results: Sequence[ToolResult]) -> None:
        """Record tool results so the next turn can use them."""
        ...


class LLM(Protocol):
    """A language model provider."""

    def start(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> Conversation:
        """Open a conversation for one run."""
        ...
