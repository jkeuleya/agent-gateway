# ADR 0001: Bidirectional gRPC stream between gateway and agent

- **Status:** accepted
- **Date:** 2026-12-01

## Context

The gateway (Go) and the agent service (Python) need a contract. Three
requirements shape it:

1. Answers must stream to the client token by token.
2. Tools are executed by the **gateway**, not the agent: it owns timeouts,
   retries, rate limits, parallelism, and metrics for every external call.
   The agent only decides *which* tools to call.
3. One run can loop several times: the LLM asks for tools, reads the
   results, and may ask for more before answering.

## Decision

A single bidirectional streaming RPC,
`AgentService.Run(stream RunRequest) returns (stream RunResponse)`, defined
in `proto/agentgateway/v1/agent.proto`:

- The gateway opens the stream with `StartRun` (messages + available tools).
- The agent streams `TextDelta` chunks and `ToolCalls` requests.
- The gateway runs each batch of tool calls in parallel and answers with one
  `ToolResults` message.
- The agent ends with `RunCompleted` (citations, token usage).
- Errors use gRPC status codes. A tool failure is not an RPC error: it is
  sent back as `ToolResult.error` so the LLM can react to it.

Tool arguments and outputs are JSON strings, because LLM providers produce
and consume JSON for tool calls; converting through `google.protobuf.Struct`
would add work without adding type safety.

Code is generated with [buf](https://buf.build) (run in Docker, see the
`Makefile`) and committed, so each service builds without the toolchain.

## Alternatives considered

- **Server streaming plus a separate `ExecuteTool` RPC from agent to
  gateway**: needs the gateway to also be a gRPC server for the agent, and
  ties two calls together through a run ID. More moving parts.
- **Agent executes tools itself**: simpler contract, but moves resilience
  and observability of external calls into Python, which defeats the
  purpose of the gateway.
- **HTTP/JSON with SSE between services**: no typed contract and no native
  bidirectional streaming.

## Consequences

- The gateway drives a small state machine per run (waiting for events,
  running tools, sending results).
- The agent loop is stateless across runs: everything it needs comes in
  `StartRun`.
- Contract changes go through `make proto`, and `buf lint` keeps them
  consistent.
