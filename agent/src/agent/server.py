"""gRPC server: translates the `AgentService.Run` stream into the agent loop."""

import json
import logging
from collections.abc import Sequence

import grpc

from agent.llm import LLM, LLMError, Message, ToolCall, ToolResult, ToolSpec
from agent.loop import RunIO, TurnLimitExceeded, run_agent
from agent.rag.search import SEARCH_TOOL, Retriever, SearchingIO
from agentgateway.v1 import agent_pb2 as pb
from agentgateway.v1 import agent_pb2_grpc

log = logging.getLogger(__name__)

_ROLES = {pb.ROLE_USER: "user", pb.ROLE_ASSISTANT: "assistant"}


class ProtocolError(Exception):
    """The gateway sent something the contract does not allow."""


class AgentServicer(agent_pb2_grpc.AgentServiceServicer):
    """Serves one agent run per `Run` stream.

    With a `retriever`, the LLM also gets the `search_docs` tool, which the
    agent runs itself, and the run ends with the passages it retrieved.
    """

    def __init__(
        self, llm: LLM, max_turns: int = 5, retriever: Retriever | None = None
    ) -> None:
        self._llm = llm
        self._max_turns = max_turns
        self._retriever = retriever

    async def Run(self, request_iterator, context: grpc.aio.ServicerContext) -> None:
        try:
            start = await _read_start(context)
            log.info(
                "run %s started: %d message(s), %d tool(s) available",
                start.run_id,
                len(start.messages),
                len(start.tools),
            )
            tools = [_tool_spec(t) for t in start.tools]
            io: RunIO = _StreamIO(context)
            searching = None
            if self._retriever:
                if any(t.name == SEARCH_TOOL.name for t in tools):
                    raise ProtocolError(f"tool name {SEARCH_TOOL.name} is reserved")
                tools.append(SEARCH_TOOL)
                io = searching = SearchingIO(io, self._retriever)
            conversation = self._llm.start([_message(m) for m in start.messages], tools)
            usage = await run_agent(conversation, io, self._max_turns)
        except ProtocolError as err:
            log.warning("run rejected: %s", err)
            await context.abort(grpc.StatusCode.INVALID_ARGUMENT, str(err))
        except TurnLimitExceeded as err:
            log.warning("run %s stopped: %s", start.run_id, err)
            await context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED, str(err))
        except LLMError as err:
            log.error("run %s failed: %s", start.run_id, err)
            await context.abort(grpc.StatusCode.UNAVAILABLE, str(err))
        citations = searching.citations if searching else []
        log.info(
            "run %s completed: %d input / %d output tokens, %d citation(s)",
            start.run_id,
            usage.input_tokens,
            usage.output_tokens,
            len(citations),
        )
        await context.write(
            pb.RunResponse(
                completed=pb.RunCompleted(
                    citations=[
                        pb.Citation(source=c.source, snippet=c.text) for c in citations
                    ],
                    usage=pb.Usage(
                        input_tokens=usage.input_tokens,
                        output_tokens=usage.output_tokens,
                    )
                )
            )
        )


def create_server(
    llm: LLM, address: str, retriever: Retriever | None = None
) -> tuple[grpc.aio.Server, int]:
    """Build a server for `llm` (not started yet) and return its bound port."""
    server = grpc.aio.server()
    servicer = AgentServicer(llm, retriever=retriever)
    agent_pb2_grpc.add_AgentServiceServicer_to_server(servicer, server)
    port = server.add_insecure_port(address)
    return server, port


class _StreamIO:
    """`RunIO` over the gRPC stream: the gateway runs the tools."""

    def __init__(self, context: grpc.aio.ServicerContext) -> None:
        self._context = context

    async def send_text(self, text: str) -> None:
        await self._context.write(pb.RunResponse(text_delta=pb.TextDelta(text=text)))

    async def run_tools(self, calls: Sequence[ToolCall]) -> list[ToolResult]:
        await self._context.write(
            pb.RunResponse(
                tool_calls=pb.ToolCalls(
                    calls=[
                        pb.ToolCall(
                            call_id=c.id,
                            name=c.name,
                            arguments_json=json.dumps(c.arguments),
                        )
                        for c in calls
                    ]
                )
            )
        )
        request = await _read(self._context)
        if request.WhichOneof("payload") != "tool_results":
            raise ProtocolError("expected tool_results")
        by_id = {r.call_id: r for r in request.tool_results.results}
        if by_id.keys() != {c.id for c in calls}:
            raise ProtocolError("tool_results must answer every call exactly once")
        return [_tool_result(by_id[c.id]) for c in calls]


async def _read(context: grpc.aio.ServicerContext) -> pb.RunRequest:
    request = await context.read()
    if request is grpc.aio.EOF:
        raise ProtocolError("stream closed before the run finished")
    return request


async def _read_start(context: grpc.aio.ServicerContext) -> pb.StartRun:
    request = await _read(context)
    if request.WhichOneof("payload") != "start":
        raise ProtocolError("first message must be start")
    return request.start


def _message(m: pb.Message) -> Message:
    role = _ROLES.get(m.role)
    if role is None:
        raise ProtocolError(f"unknown role {m.role}")
    return Message(role=role, text=m.content)


def _tool_spec(t: pb.ToolDefinition) -> ToolSpec:
    try:
        schema = json.loads(t.input_schema_json)
    except json.JSONDecodeError as err:
        raise ProtocolError(f"tool {t.name}: invalid input_schema_json") from err
    return ToolSpec(name=t.name, description=t.description, input_schema=schema)


def _tool_result(r: pb.ToolResult) -> ToolResult:
    if r.WhichOneof("outcome") == "error":
        return ToolResult(call_id=r.call_id, content=r.error, is_error=True)
    return ToolResult(call_id=r.call_id, content=r.output_json)
