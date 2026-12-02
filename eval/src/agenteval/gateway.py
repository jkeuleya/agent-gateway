"""Ask the gateway a question through its public API, POST /v1/ask (SSE)."""

import json
import time
from collections.abc import AsyncIterable, AsyncIterator
from dataclasses import dataclass
from typing import Any

import httpx


# The gateway's public message when it cannot reach the agent at all.
AGENT_UNAVAILABLE = "the agent is unavailable"


class RunError(Exception):
    """The gateway streamed an `error` event instead of an answer."""

    @property
    def infrastructure(self) -> bool:
        """True when nothing answered, as opposed to the assistant failing."""
        return str(self) == AGENT_UNAVAILABLE


@dataclass
class Answer:
    run_id: str
    text: str
    citations: list[dict[str, str]]  # {"source", "snippet"}
    usage: dict[str, int]  # {"input_tokens", "output_tokens"}
    latency_s: float


async def ask(client: httpx.AsyncClient, question: str) -> Answer:
    """Stream one answer. Raises RunError, or httpx errors for transport issues."""
    start = time.monotonic()
    async with client.stream("POST", "/v1/ask", json={"question": question}) as resp:
        resp.raise_for_status()
        text: list[str] = []
        async for event, data in parse_sse(resp.aiter_lines()):
            match event:
                case "text":
                    text.append(data["text"])
                case "error":
                    raise RunError(data["error"])
                case "done":
                    return Answer(
                        run_id=resp.headers.get("X-Run-Id", ""),
                        text="".join(text),
                        citations=data["citations"],
                        usage=data["usage"],
                        latency_s=round(time.monotonic() - start, 2),
                    )
    raise RunError("the stream ended without a done event")


async def parse_sse(lines: AsyncIterable[str]) -> AsyncIterator[tuple[str, Any]]:
    """Yield (event, JSON data) for each event of a Server-Sent Events stream."""
    event, data = "", []
    async for line in lines:
        if line == "":
            if data:
                yield event, json.loads("\n".join(data))
            event, data = "", []
        elif line.startswith("event:"):
            event = line.removeprefix("event:").strip()
        elif line.startswith("data:"):
            data.append(line.removeprefix("data:").strip())
