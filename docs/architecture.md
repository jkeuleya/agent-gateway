# Architecture

## Components

| Component | Role |
|---|---|
| Go gateway (`gateway/`) | Public HTTP API with SSE streaming. Owns everything that touches the outside world at runtime: auth, rate limiting, timeouts, tool execution, metrics. |
| Python agent (`agent/`) | Agent loop and RAG: builds the LLM prompt, decides which tools to call, writes the answer with citations. |
| Contract (`proto/`) | gRPC definition shared by both services. Generated code lives in `gateway/gen/` and `agent/src/agentgateway/`. |

## Life of a request

```mermaid
sequenceDiagram
    participant C as Client
    participant G as Go gateway
    participant A as Python agent
    participant T as Tools

    C->>G: POST question (SSE)
    G->>A: Run: StartRun(messages, tools)
    A-->>G: TextDelta*
    G-->>C: SSE text events
    A-->>G: ToolCalls(call 1, call 2)
    par in parallel
        G->>T: call 1
        G->>T: call 2
    end
    G->>A: ToolResults
    A-->>G: TextDelta*
    G-->>C: SSE text events
    A-->>G: RunCompleted(citations, usage)
    G-->>C: SSE done event
```

The gateway ↔ agent link is one bidirectional gRPC stream per run; see
[ADR 0001](adr/0001-bidirectional-grpc-stream.md) for why.

## Contract

`proto/agentgateway/v1/agent.proto` defines `AgentService.Run`:

| Direction | Message | Meaning |
|---|---|---|
| gateway → agent | `StartRun` | First message: run ID, conversation, available tools |
| gateway → agent | `ToolResults` | Results (or errors) for one `ToolCalls` batch |
| agent → gateway | `TextDelta` | Chunk of the answer |
| agent → gateway | `ToolCalls` | Independent tool calls to run in parallel |
| agent → gateway | `RunCompleted` | End of run: citations and token usage |

Regenerate code after changing the contract with `make proto` (needs Docker).
