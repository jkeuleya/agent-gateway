"""End-to-end tests over a real gRPC connection on localhost."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import grpc
import pytest
from fakes import FakeLLM

from agent.llm import LLMError, Message, TextChunk, ToolCall, ToolSpec, Usage
from agent.server import create_server
from agentgateway.v1 import agent_pb2 as pb
from agentgateway.v1 import agent_pb2_grpc

WEATHER_TOOL = pb.ToolDefinition(
    name="weather",
    description="Current weather in a city",
    input_schema_json='{"type": "object"}',
)


@asynccontextmanager
async def serve(llm: FakeLLM) -> AsyncIterator[agent_pb2_grpc.AgentServiceStub]:
    server, port = create_server(llm, "127.0.0.1:0")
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
