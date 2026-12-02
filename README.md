# agent-gateway

A production-minded platform for running LLM agents: a **Go gateway** handles
traffic, concurrency, and observability, while **Python services** handle the
AI side: agent loop, retrieval-augmented generation (RAG), and evaluation.

The demo use case is a question-answering assistant over technical
documentation that cites its sources and calls tools.

> **Status:** work in progress. See the [roadmap](#roadmap).

## Why this project

Prototyping an agent in a notebook is easy. Running one reliably is not. This
project focuses on the parts that matter in production:

- **Streaming** responses to clients (Server-Sent Events)
- **Resilience**: timeouts, retries, cancellation, rate limiting
- **Concurrency**: parallel tool calls
- **Observability**: latency, token cost, and tool failure metrics
- **Measured quality**: an evaluation harness instead of "it looks right"

## Architecture

```mermaid
flowchart LR
    C[Client] -- HTTP + SSE --> G[Go gateway]
    G -- gRPC --> A[Python agent service]
    G --> T[Tools]
    A --> R[(Postgres + pgvector)]
    A --> L[LLM provider]
    G --> M[Prometheus / OpenTelemetry]
```

| Component | Language | Responsibility |
|---|---|---|
| `gateway/` | Go | Public API, SSE streaming, auth, rate limiting, orchestration, tool execution, metrics |
| `agent/` | Python | Agent loop (plan, call tools, observe), RAG pipeline, LLM calls |
| `eval/` | Python | Evaluation harness: test questions, a judge model, scores and cost ([results](eval/README.md#results)) |
| `proto/` | Protobuf | gRPC contract between the gateway and the agent service |

How a request flows through the system: [docs/architecture.md](docs/architecture.md).
Design decisions: [docs/adr/](docs/adr/).

## Tech stack

Go · Python · gRPC · Postgres + pgvector · Redis · Prometheus · OpenTelemetry · Docker Compose

## Quick start

Requirements: Docker, and an [Anthropic API key](https://platform.claude.com/)
(answers call the Claude API, which is billed).

```bash
cp .env.example .env          # then fill in ANTHROPIC_API_KEY
docker compose up --build     # Postgres, docs indexing, agent and gateway
```

Ask a question; the answer streams back as Server-Sent Events (`-N` turns
off curl's buffering):

```bash
curl -N -X POST localhost:8080/v1/ask -d '{"question": "Who runs the tools?"}'
```

The stream is a series of `text` events with chunks of the answer, then
either a `done` event (citations and token usage) or an `error` event.

Besides searching the docs, Claude can ask the gateway to read the
repository's code (`read_file`) and its history (`git_log`), so a question
such as "how is the run timeout implemented, and when was it added?" gets an
answer from the docs, the code and the commits.

## Development

Requirements: Go 1.27+, Python 3.14+ with [uv](https://docs.astral.sh/uv/), Docker.
To run the services from source, stop the Docker stack first
(`docker compose down`): they use the same ports.

```bash
make proto                         # lint the contract, regenerate Go and Python code
(cd gateway && go build ./... && go test ./...)  # build and test the gateway
(cd agent && uv sync)              # install the agent's dependencies
(cd agent && uv run pytest)        # run the agent's tests (no API key needed)
docker compose up -d --wait postgres  # start only Postgres + pgvector on 127.0.0.1:55432
uv run --project agent python -m agent.rag.ingest README.md docs  # index the docs
(cd agent && uv run python -m agent)  # serve the agent on 127.0.0.1:50051 (calls Claude)
(cd gateway && go run ./cmd/gateway)  # serve the HTTP API on 127.0.0.1:8080
(cd eval && uv run pytest)         # run the evaluation harness's tests (free)
(cd eval && uv run python -m agenteval)  # run the evaluation against the gateway (billed)
```

The RAG corpus is this repository's own documentation. Ingestion splits it
into chunks, embeds them locally with fastembed (`BAAI/bge-small-en-v1.5`,
downloaded once, no API key) and replaces the chunks stored in Postgres.
While answering, Claude searches these chunks with a `search_docs` tool and
the run ends with the passages it used as citations. The agent needs
Postgres running to start. The
database tests are skipped unless `DATABASE_URL` is set; with Postgres
running, run them with
`DATABASE_URL=postgresql://agent:agent@127.0.0.1:55432/agent uv run pytest`.

Running the agent for real calls the Claude API, which is billed. Credentials:
either sign in once with the [`ant` CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)
(`ant auth login`), or copy `.env.example` to `.env`, fill in
`ANTHROPIC_API_KEY` and load it with `set -a; . ./.env; set +a`. `.env` is
git-ignored.

Generated code is committed, so `make proto` is only needed after editing
`proto/`.

## Roadmap

- [x] Repository skeleton and gRPC contract
- [x] Python agent service with RAG
- [x] Go gateway with SSE streaming and timeouts
- [x] Gateway tools (code and git history) run in parallel
- [x] One-command setup with Docker Compose
- [x] Evaluation harness and results
- [ ] Polished README and public repository

Later:

- Rate limiting, per client and overall
- Metrics and tracing (Prometheus, OpenTelemetry)
