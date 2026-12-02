# agent-gateway

A question-answering assistant for this repository, built the way an LLM
service runs in production: a **Go gateway** handles the traffic (HTTP
streaming, timeouts, cancellation, parallel tool execution), and a **Python
agent** handles the AI side (agent loop, retrieval-augmented generation
with Claude). An **evaluation harness** measures how often it answers
correctly.

Ask it about the project and it searches the docs, reads the code, checks
the git history, and answers with its sources.

## Why this project

Prototyping an agent in a notebook is easy. Running one reliably is not.
This project focuses on the parts that matter in production:

- **Streaming**: answers reach the client token by token over Server-Sent
  Events, through one bidirectional gRPC stream between the two services.
- **Resilience**: a deadline per run that reaches the agent, cancellation
  when the client leaves, a timeout per tool call, graceful shutdown, and
  tool failures returned to the LLM instead of failing the run.
- **Concurrency**: the tool calls of one turn run in parallel.
- **Safe tools**: the code-reading tool is confined to the repository and
  never reads secrets.
- **Measured quality**: an [evaluation](eval/README.md) of 15 questions
  graded by a judge model, instead of "it looks right".

## Architecture

```mermaid
flowchart LR
    C[Client] -- HTTP + SSE --> G[Go gateway]
    G -- gRPC stream --> A[Python agent]
    G --> T[Tools: read_file, git_log]
    A --> R[(Postgres + pgvector)]
    A --> L[Claude API]
```

| Component | Language | Responsibility |
|---|---|---|
| `gateway/` | Go | Public API, SSE streaming, run deadlines and cancellation, parallel execution of the code and git tools |
| `agent/` | Python | Agent loop, RAG (local embeddings, pgvector search), Claude calls |
| `eval/` | Python | Evaluation harness: test questions, a judge model, scores and cost |
| `proto/` | Protobuf | gRPC contract between the gateway and the agent |

How a request flows through the system: [docs/architecture.md](docs/architecture.md).

Design decisions:

- [ADR 0001](docs/adr/0001-bidirectional-grpc-stream.md): one bidirectional
  gRPC stream per run, and the gateway runs the tools.
- [ADR 0002](docs/adr/0002-agent-side-retrieval.md): the agent runs the
  documentation search itself.

## Tech stack

Go · Python · gRPC + Protobuf · Claude (Anthropic SDK) · Postgres + pgvector ·
fastembed · Docker Compose

## Example

```console
$ curl -N -X POST localhost:8080/v1/ask \
    -d '{"question": "What happens if the agent takes too long to answer? Answer in 3 sentences."}'
event: text
data: {"text":"Each run"}

event: text
data: {"text":" has"}

event: text
data: {"text":" a deadline set"}

...

event: done
data: {"citations":[{"source":"docs/architecture.md","snippet":"Timeouts and cancellation: ..."}, ...],"usage":{"input_tokens":2062,"output_tokens":230}}
```

Put together, the answer reads:

> Each run has a deadline set by `RUN_TIMEOUT`, and the gateway passes that
> deadline to the agent over gRPC (docs/architecture.md). When the deadline
> is reached, the run stops and the client gets an error event saying "the
> agent did not answer in time" (docs/architecture.md). The HTTP server
> deliberately sets no `WriteTimeout`, so `RUN_TIMEOUT` is the only limit on
> how long an answer can stream (docs/architecture.md).

Behind it, Claude asked for one `search_docs` call, the agent found the
closest passages in pgvector, and Claude answered from them: two Claude
calls, 3.5 seconds.

## Results

On 15 test questions about the docs, the code and the history, including
two trap questions about features that do not exist, the assistant
(Claude Opus 5.5) answers **12 correctly (80%)**, for about 6 cents per
question. The [evaluation write-up](eval/README.md#results) shows the
method, the failures and what they reveal.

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
- [x] Polished README and public repository

Later:

- Raise the turn limit for code questions, which can run out of turns
  (found by the evaluation)
- Keep the text Claude writes between tool calls out of the final answer
  (found by the evaluation)
- Rate limiting, per client and overall
- Metrics and tracing (Prometheus, OpenTelemetry)

## License

[MIT](LICENSE)
