"""End-to-end tests over a real gRPC connection on localhost."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import grpc
import pytest
from fakes import FakeLLM, FakeRetriever

from agent.llm import LLMError, Message, TextChunk, ToolCall, ToolSpec, Usage
from agent.rag.chunking import Chunk
from agent.rag.search import SEARCH_TOOL
from agent.server import create_server
from agentgateway.v1 import agent_pb2 as pb
from agentgateway.v1 import agent_pb2_grpc

WEATHER_TOOL = pb.ToolDefinition(
    name="weather",
    description="Current weather in a city",
    input_schema_json='{"type": "object"}',
)


@asynccontextmanager
async def serve(
    llm: FakeLLM, retriever: FakeRetriever | None = None
) -> AsyncIterator[agent_pb2_grpc.AgentServiceStub]:
    server, port = create_server(llm, "127.0.0.1:0", retriever)  # type: ignore[arg-type]
    await server.start()
    try:
        async with grpc.aio.insecure_channel(f"127.0.0.1:{port}") as channel:
            yield agent_pb2_grpc.AgentServiceStub(channel)
    finally:
        await server.stop(grace=None)


def start_request() -> pb.RunRequest:
    return pb.RunRequest(
        start=pb.StartRun(
            run_id="run-1",
            messages=[pb.Message(role=pb.ROLE_USER, content="Weather in Paris?")],
            tools=[WEATHER_TOOL],
        )
    )


async def test_run_with_tool_call() -> None:
    llm = FakeLLM(
        [
            [ToolCall(id="c1", name="weather", arguments={"city": "Paris"})],
            [TextChunk("Sunny."), Usage(30, 9)],
        ]
    )
    async with serve(llm) as stub:
        call = stub.Run()
        await call.write(start_request())

        response = await call.read()
        (tool_call,) = response.tool_calls.calls
        assert tool_call.name == "weather"
        assert json.loads(tool_call.arguments_json) == {"city": "Paris"}

        await call.write(
            pb.RunRequest(
                tool_results=pb.ToolResults(
                    results=[pb.ToolResult(call_id="c1", output_json='"sunny"')]
                )
            )
        )
        assert (await call.read()).text_delta.text == "Sunny."
        completed = (await call.read()).completed
        assert completed.usage.input_tokens == 30
        assert completed.usage.output_tokens == 9

    conversation = llm.conversation
    assert conversation.messages == [Message("user", "Weather in Paris?")]
    assert conversation.tools == [
        ToolSpec("weather", "Current weather in a city", {"type": "object"})
    ]


async def test_first_message_must_be_start() -> None:
    async with serve(FakeLLM([])) as stub:
        call = stub.Run()
        await call.write(pb.RunRequest(tool_results=pb.ToolResults()))

        with pytest.raises(grpc.aio.AioRpcError) as err:
            await call.read()
        assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_tool_results_must_match_calls() -> None:
    llm = FakeLLM([[ToolCall(id="c1", name="weather", arguments={})]])
    async with serve(llm) as stub:
        call = stub.Run()
        await call.write(start_request())
        await call.read()
        await call.write(
            pb.RunRequest(
                tool_results=pb.ToolResults(
                    results=[pb.ToolResult(call_id="other", output_json="{}")]
                )
            )
        )

        with pytest.raises(grpc.aio.AioRpcError) as err:
            await call.read()
        assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT


async def test_llm_failure_is_unavailable() -> None:
    async with serve(FakeLLM([[LLMError("provider down")]])) as stub:
        call = stub.Run()
        await call.write(start_request())

        with pytest.raises(grpc.aio.AioRpcError) as err:
            await call.read()
        assert err.value.code() == grpc.StatusCode.UNAVAILABLE


async def test_search_docs_runs_in_the_agent_and_is_cited() -> None:
    chunk = Chunk("docs/adr/0001.md", "Decision", "The gateway runs tools.")
    llm = FakeLLM(
        [
            [ToolCall(id="s1", name="search_docs", arguments={"query": "tools"})],
            [TextChunk("The gateway does."), Usage(50, 7)],
        ]
    )
    async with serve(llm, FakeRetriever([chunk])) as stub:
        call = stub.Run()
        await call.write(start_request())

        # No ToolCalls message: the gateway never sees the search.
        assert (await call.read()).text_delta.text == "The gateway does."
        completed = (await call.read()).completed
        assert [(c.source, c.snippet) for c in completed.citations] == [
            ("docs/adr/0001.md", "The gateway runs tools.")
        ]

    assert llm.conversation.tools[-1] == SEARCH_TOOL


async def test_gateway_cannot_define_search_docs() -> None:
    request = start_request()
    request.start.tools.append(
        pb.ToolDefinition(name="search_docs", input_schema_json="{}")
    )
    async with serve(FakeLLM([]), FakeRetriever()) as stub:
        call = stub.Run()
        await call.write(request)

        with pytest.raises(grpc.aio.AioRpcError) as err:
            await call.read()
        assert err.value.code() == grpc.StatusCode.INVALID_ARGUMENT
        assert "reserved" in (err.value.details() or "")
