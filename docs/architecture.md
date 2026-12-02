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

## Go gateway

The gateway lives in `gateway/` and is split into small packages:

| Package | Role |
|---|---|
| `cmd/gateway` | Entry point: reads the configuration, connects to the agent, serves HTTP and shuts down gracefully on SIGINT/SIGTERM (running answers get up to `RUN_TIMEOUT` to finish). |
| `internal/api` | HTTP handlers and the SSE writer. |
| `internal/agent` | gRPC client for `AgentService.Run`: sends `StartRun` with the tool definitions, forwards text, runs each `ToolCalls` batch and returns the citations and usage. |
| `internal/tools` | The tools the gateway runs for the LLM, and their parallel execution. |

Configuration comes from the environment: `GATEWAY_ADDRESS` (default
`127.0.0.1:8080`), `AGENT_ADDRESS` (default `127.0.0.1:50051`) and
`RUN_TIMEOUT` (default `60s`), `REPO_DIR` (the repository the tools read,
default `..` since the gateway runs from `gateway/`) and `TOOL_TIMEOUT`
(default `5s`). The gRPC connection is lazy, so the gateway starts even if
the agent is not up yet.

HTTP API:

| Route | Meaning |
|---|---|
| `POST /v1/ask` | Body `{"question": "..."}` (at most 4000 characters, body at most 64 KB). Answers `400` for invalid JSON or an empty or too long question; otherwise `200` with an SSE stream and an `X-Run-Id` header. |
| `GET /healthz` | `204`: the gateway is up. |

SSE events on `/v1/ask`:

| Event | Data |
|---|---|
| `text` | `{"text": "..."}`: a chunk of the answer |
| `done` | `{"citations": [{"source", "snippet"}], "usage": {"input_tokens", "output_tokens"}}` |
| `error` | `{"error": "..."}`: a short public message; details stay in the logs |

Timeouts and cancellation: each run gets a deadline of `RUN_TIMEOUT`, which
gRPC passes on to the agent. If the client disconnects, the run's context is
cancelled, the gRPC stream closes and the agent stops too. The HTTP server
sets `ReadHeaderTimeout` and `IdleTimeout` but no `WriteTimeout`, since an
answer streams for as long as the run timeout allows.

Error events:

| Cause | Message |
|---|---|
| Run deadline reached | `the agent did not answer in time` |
| Agent unreachable (`UNAVAILABLE`) | `the agent is unavailable` |
| Anything else (turn limit, protocol error, stream ended without `RunCompleted`) | `the run failed` |

### Tools

The documentation search (`search_docs`) runs in the agent (ADR 0002). The
gateway runs the other tools, which give the assistant what the indexed docs
cannot: the code as it is now, and its history.

| Tool | Arguments | Result |
|---|---|---|
| `read_file` | `path`, relative to the repository root (`.` for the root) | A file's content (`path`, `content`, `truncated` past 64 KB), or a directory's entries (directories end with `/`, at most 200) |
| `git_log` | optional `path` and `limit` (1 to 50, default 10) | The latest commits, newest first: `commit` (short hash), `date`, `subject` |

All the calls of one `ToolCalls` batch run in parallel, one goroutine each,
and their results go back in call order. Each call has its own
`TOOL_TIMEOUT`. A failure never fails the run: an unknown tool, invalid
arguments (unknown fields are refused, so a typo is reported), an error, a
timeout or even a panic becomes an error result that the LLM can react to.

`read_file` reads through an `os.Root`, which refuses any path that leaves
the repository, through `..` or a symlink. It also refuses `.env` files
(except `.env.example`), anything under `.git`, symlinks and binary files;
directory listings leave out the `.env` files and `.git`. `git_log` passes the path after
`--` with `--literal-pathspecs`, so it is never read as an option or as git
pathspec magic.

Logs use `slog`: one line per run start and end (duration, citation count,
tokens) and one per tool call (name, duration, error), never the question
text or the tool arguments.

Tests (`go test ./...`) need no network: the client tests serve a fake agent
over an in-memory gRPC connection (`bufconn`), the handler tests use a fake
runner with `httptest`, and the tool tests use temporary directories and
git repositories.

## Running the stack

`compose.yaml` runs everything with `docker compose up --build`:

| Service | Role |
|---|---|
| `postgres` | Postgres + pgvector, on `127.0.0.1:55432` |
| `ingest` | One-shot job, from the agent image: indexes `README.md` and `docs/`, then exits. The agent starts only once it succeeded. |
| `agent` | The Python agent (`agent/Dockerfile`), reachable only from the other containers. `ANTHROPIC_API_KEY` comes from `.env`. |
| `gateway` | The Go gateway (`gateway/Dockerfile`), on `127.0.0.1:8080`, with the repository mounted read-only at `/repo` for its tools |

The agent image bakes in the embedding model, so containers start without
downloading anything, and runs as a non-root user; the gateway is a static
binary on Alpine (with git, for `git_log`), running as `nobody`.

## Python agent

The agent service lives in `agent/src/agent/` and is split so that the LLM
provider can be swapped without touching the loop or the gRPC layer:

| Module | Role |
|---|---|
| `llm.py` | Provider-neutral types (`Message`, `ToolCall`, `TextChunk`, `Usage`...) and the `LLM` / `Conversation` interfaces. An adapter keeps the provider's own history, so provider details (such as thinking blocks) survive between turns. |
| `loop.py` | `run_agent`: asks the LLM for a turn, forwards text, hands tool calls to a `RunIO` and feeds the results back, until the LLM answers without tools or the turn limit is reached. |
| `server.py` | `AgentServicer`: implements `AgentService.Run`, converts protobuf messages to domain types and back, and maps errors to gRPC status codes. `create_server` builds the gRPC server. |
| `claude.py` | `ClaudeLLM`: the `LLM` adapter for Claude (Anthropic SDK, model `claude-opus-5-5` by default). Streams text, keeps the API history with each response appended unchanged (thinking blocks included), and guards tool calls (see below). |
| `__main__.py` | Entry point: `python -m agent` serves Claude on `AGENT_ADDRESS` (default `127.0.0.1:50051`), model from `CLAUDE_MODEL`, with documentation search over the database at `DATABASE_URL`. |

Error mapping on the `Run` stream:

| Situation | gRPC status |
|---|---|
| First message is not `StartRun`, unknown role, invalid tool schema, a gateway tool named `search_docs`, `ToolResults` that do not answer each call exactly once, stream closed early | `INVALID_ARGUMENT` |
| The LLM still asks for tools after `max_turns` turns | `RESOURCE_EXHAUSTED` |
| The LLM provider fails (API error, truncated tool input, no usable turn after retries) | `UNAVAILABLE` |

How the Claude adapter guards tool calls (tool inputs are streamed eagerly,
so the API does not validate them):

- `stop_reason: refusal`: the turn ends and no tool runs.
- `stop_reason: max_tokens` with a tool call: the input may be cut off, so
  the run fails instead of running it.
- A tool input that is not a JSON object goes back to Claude as an error
  `tool_result`, so it can try again; if the SDK cannot parse it at all, the
  turn is re-issued (at most 3 attempts).
- Checking arguments against the tool's JSON schema is the gateway's job,
  since it runs the tools: it answers with an error result on mismatch.

Logs go to the console (standard `logging`, INFO level): one line per run
start and end, per turn of the loop, per Claude call (model, attempt,
`stop_reason`, token counts) and per tool round trip, plus warnings for
retries and failures. They record names and counts only, never message text
or tool arguments.

### RAG

The `agent/src/agent/rag/` package indexes and searches the documentation
corpus (this repository's own Markdown docs):

| Module | Role |
|---|---|
| `chunking.py` | Splits Markdown into chunks: one per section, cut between paragraphs past 1500 characters; code fences stay whole. Each chunk keeps its source file and heading, for citations. |
| `embedding.py` | `Embedder` interface and `FastEmbedder`, a local fastembed model (`BAAI/bge-small-en-v1.5`, 384 dimensions). Queries and passages are encoded differently, as the model expects. |
| `store.py` | `ChunkStore` in Postgres + pgvector: a `chunks` table with an HNSW index, atomic corpus replacement, and search by cosine distance. |
| `ingest.py` | Command line: `python -m agent.rag.ingest PATH...` loads Markdown files and directories into the store. |
| `search.py` | The `search_docs` tool: `Retriever` (embed the query, return the 5 closest chunks) and `SearchingIO`, which answers `search_docs` calls in the agent and forwards every other call to the gateway. |

Postgres runs from `compose.yaml` (image `pgvector/pgvector:pg18`) on
`127.0.0.1:55432`; `DATABASE_URL` overrides the address. Ingestion replaces
the whole corpus in one transaction, so a search never sees a half-loaded
corpus and deleted files leave no stale chunks.

At answer time the LLM gets a `search_docs` tool and decides when to search
and with which words; it may search several times. The **agent** runs these
searches, not the gateway (see
[ADR 0002](adr/0002-agent-side-retrieval.md)): each result is a JSON list of
passages (`source`, `section`, `text`), and every passage retrieved during
the run comes back, without duplicates, in `RunCompleted.citations`
(`source` = file path, `snippet` = passage text). A failed search is a tool
error the LLM can react to.

Tests (`agent/tests/`) use a scripted fake LLM, a fake Anthropic client and
a real gRPC server on localhost, so they need no network or API key. RAG
tests use a fake keyword-count embedder; the store tests need Postgres and
are skipped unless `DATABASE_URL` is set. Each one runs in a throwaway
database.
