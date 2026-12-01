"""`LLM` backed by Claude, through the official Anthropic SDK.

The conversation keeps the history in the API's own format and appends each
response's content unchanged, so thinking blocks survive between turns.
"""

import json
import logging
from collections.abc import AsyncIterator, Sequence
from typing import Any

import anthropic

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

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
MAX_TOKENS = 64000
# Attempts per turn when Claude's output cannot be used as is
# (unparseable or non-object tool input).
MAX_ATTEMPTS = 3


class ClaudeLLM:
    """Starts Claude conversations. Credentials come from the client."""

    def __init__(
        self, client: anthropic.AsyncAnthropic, model: str = DEFAULT_MODEL
    ) -> None:
        self._client = client
        self._model = model

    def start(
        self, messages: Sequence[Message], tools: Sequence[ToolSpec]
    ) -> "ClaudeConversation":
        return ClaudeConversation(
            self._client,
            self._model,
            [{"role": m.role, "content": m.text} for m in messages],
            [_tool_param(t) for t in tools],
        )


class ClaudeConversation:
    """One run's conversation with Claude."""

    def __init__(
        self,
        client: anthropic.AsyncAnthropic,
        model: str,
        history: list[dict[str, Any]],
        tools: list[dict[str, Any]],
    ) -> None:
        self._client = client
        self._model = model
        self._history = history
        self._tools = tools
        # tool_result blocks to send with the next request.
        self._pending: list[dict[str, Any]] = []

    async def turn(self) -> AsyncIterator[TurnEvent]:
        for attempt in range(1, MAX_ATTEMPTS + 1):
            self._flush_tool_results()
            log.info(
                "calling %s (attempt %d/%d, %d message(s) in history)",
                self._model,
                attempt,
                MAX_ATTEMPTS,
                len(self._history),
            )
            streamed = False
            try:
                async with self._client.messages.stream(**self._request()) as stream:
                    async for event in stream:
                        if event.type == "text":
                            streamed = True
                            yield TextChunk(event.text)
                    response = await stream.get_final_message()
            except ValueError as err:
                # The SDK could not parse a tool input. Re-issue the turn,
                # unless part of the answer already went out to the client.
                if streamed:
                    raise LLMError("Claude produced unparseable tool input") from err
                log.warning("unparseable tool input, re-issuing the turn: %s", err)
                continue
            except anthropic.APIError as err:
                raise LLMError(f"Claude API error: {err}") from err

            log.info(
                "Claude replied: stop_reason=%s, %d input / %d output tokens",
                response.stop_reason,
                response.usage.input_tokens,
                response.usage.output_tokens,
            )
            yield Usage(response.usage.input_tokens, response.usage.output_tokens)
            self._history.append({"role": "assistant", "content": response.content})
            calls = self._tool_calls(response)
            if calls or not self._pending:
                for call in calls:
                    yield call
                return
            log.warning("every tool input was invalid, sending errors back")
        raise LLMError(f"no usable turn from Claude after {MAX_ATTEMPTS} attempts")

    def add_tool_results(self, results: Sequence[ToolResult]) -> None:
        self._pending.extend(
            _tool_result(r.call_id, r.content, r.is_error) for r in results
        )

    def _request(self) -> dict[str, Any]:
        # Thinking is adaptive and always on for this model: nothing to set.
        request: dict[str, Any] = {
            "model": self._model,
            "max_tokens": MAX_TOKENS,
            "messages": self._history,
        }
        if self._tools:
            request["tools"] = self._tools
        return request

    def _flush_tool_results(self) -> None:
        if self._pending:
            self._history.append({"role": "user", "content": self._pending})
            self._pending = []

    def _tool_calls(self, response: Any) -> list[ToolCall]:
        """Tool calls that are safe to run; invalid ones become error results."""
        if response.stop_reason == "refusal":
            return []  # a refusal can cut a tool call off: never run it
        uses = [b for b in response.content if b.type == "tool_use"]
        if uses and response.stop_reason == "max_tokens":
            raise LLMError("tool input truncated by max_tokens")
        calls = []
        for use in uses:
            if isinstance(use.input, dict):
                calls.append(ToolCall(id=use.id, name=use.name, arguments=use.input))
            else:
                error = json.dumps({"INVALID_JSON": use.input}, default=str)
                self._pending.append(_tool_result(use.id, error, is_error=True))
        return calls


def _tool_param(tool: ToolSpec) -> dict[str, Any]:
    return {
        "name": tool.name,
        "description": tool.description,
        "input_schema": tool.input_schema,
        # Stream large tool inputs as they are generated. The gateway, which
        # runs the tools, validates arguments against the schema.
        "eager_input_streaming": True,
    }


def _tool_result(call_id: str, content: str, is_error: bool) -> dict[str, Any]:
    return {
        "type": "tool_result",
        "tool_use_id": call_id,
        "content": content,
        "is_error": is_error,
    }
