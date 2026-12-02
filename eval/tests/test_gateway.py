import json

import httpx
import pytest

from agenteval.gateway import RunError, ask


def sse(*events: tuple[str, dict]) -> str:
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in events)


def client(body: str) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/ask"
        assert json.loads(request.content) == {"question": "Q?"}
        return httpx.Response(
            200,
            headers={"Content-Type": "text/event-stream", "X-Run-Id": "RUN1"},
            text=body,
        )

    return httpx.AsyncClient(base_url="http://gw", transport=httpx.MockTransport(handler))


async def test_ask_collects_the_streamed_answer():
    citations = [{"source": "README.md", "snippet": "# agent-gateway"}]
    usage = {"input_tokens": 10, "output_tokens": 3}
    body = sse(
        ("text", {"text": "Hello "}),
        ("text", {"text": "world."}),
        ("done", {"citations": citations, "usage": usage}),
    )

    async with client(body) as http:
        answer = await ask(http, "Q?")

    assert answer.run_id == "RUN1"
    assert answer.text == "Hello world."
    assert answer.citations == citations
    assert answer.usage == usage
    assert answer.latency_s >= 0


async def test_ask_raises_on_an_error_event():
    body = sse(("text", {"text": "par"}), ("error", {"error": "the run failed"}))
    async with client(body) as http:
        with pytest.raises(RunError, match="the run failed"):
            await ask(http, "Q?")


async def test_ask_raises_when_the_stream_ends_early():
    async with client(sse(("text", {"text": "par"}))) as http:
        with pytest.raises(RunError, match="without a done event"):
            await ask(http, "Q?")
