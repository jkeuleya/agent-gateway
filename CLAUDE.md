# agent-gateway

Showcase project: a Go gateway (HTTP/SSE, timeouts, parallel tool execution)
in front of Python AI services (agent loop, RAG, evaluation harness), talking over gRPC.
The roadmap is done; its "Later" list holds the next ideas.
Project overview and progress: see the roadmap in `README.md`; work on the first
unchecked item and tick it when done.

## Key facts

- Layout: `proto/` (contract), `gateway/` (Go module
  `github.com/jkeuleya/agent-gateway/gateway`), `agent/` (Python, uv, src layout),
  `eval/` (evaluation harness, its own uv project), `docs/` (architecture + ADRs).
- Contract: one bidirectional stream `AgentService.Run`; the gateway executes tools
  (ADR 0001). After editing `proto/`, run `make proto` (buf in Docker) and commit
  the generated code in `gateway/gen/` and `agent/src/agentgateway/`.
- Go is installed in `~/.local/go/bin` (may not be on `PATH`).
- Gateway: `cmd/gateway` (entry point, env config), `internal/api` (HTTP
  handlers, SSE writer: `POST /v1/ask`, `GET /healthz`), `internal/agent`
  (gRPC client for `Run`), `internal/tools` (`Set` runs tool calls in
  parallel with a per-call timeout; tools `read_file` over an `os.Root`
  and `git_log`). Tests use `bufconn`, `httptest` and temp dirs, no network.
- Agent package `agent/src/agent/`: `llm.py` (provider-neutral types and
  interfaces), `loop.py` (agent loop), `server.py` (gRPC servicer),
  `claude.py` (Claude adapter, Anthropic SDK), `logs.py` (console log setup),
  `__main__.py` (`python -m agent`), `rag/` (chunking, local fastembed
  embeddings, pgvector store, `python -m agent.rag.ingest`, and the
  `search_docs` tool the agent runs itself, ADR 0002).
  Tests in `agent/tests/` use the scripted `FakeLLM` and `FakeEmbedder`/`FakeRetriever` from
  `tests/fakes.py` and a fake Anthropic client in `test_claude.py`; never call
  the real API in tests.
- Full stack in Docker: `docker compose up --build` (needs `ANTHROPIC_API_KEY`
  in `.env`; `--wait` hangs on compose v2.6 because of the one-shot `ingest`).
- Postgres + pgvector alone: `docker compose up -d --wait postgres`, on `127.0.0.1:55432`
  (5432 is taken by a local Postgres). DB tests skip unless `DATABASE_URL`
  is set: `DATABASE_URL=postgresql://agent:agent@127.0.0.1:55432/agent`.
- Eval `eval/src/agenteval/`: asks the gateway's `/v1/ask` the questions in
  `eval/cases.json`, a Sonnet 5.5 judge checks the expected facts, results in
  `eval/runs/<variant>/` (results.jsonl, traces/, errors.jsonl), write-up and
  baseline in `eval/README.md`. Failed runs score 0; only infra failures go to
  errors.jsonl. Its tests use fakes (`eval/tests/fakes.py`).
- Real Claude calls cost money: ask the user before running the agent or the
  eval live (the eval costs about $0.05-0.09 per question).
- Build/check: `cd gateway && go build ./... && go vet ./... && go test -race ./...`;
  `cd agent && uv sync && uv run pytest`; `cd eval && uv sync && uv run pytest`.

## Always-on rules

1. **Explain every change.** After creating or modifying any file, follow the
   `explain-change` skill. Never skip it, even for small edits.
2. **Commit by logical chunk.** When a coherent unit of work is done and works,
   follow the `commit-chunk` skill. Every behavior change ships with automated
   tests in the same commit (see that skill). Not one commit per file, not one giant commit.
3. **Keep docs in sync.** Every change updates the related docs (always check
   `README.md`), following the `update-docs` skill, in the same commit as the code.
   Claude owns this `CLAUDE.md` and keeps it accurate as the project evolves.
4. **English only** for code, comments, docs, commit messages, and file names.
   Exception: chat explanations to the user are in **French**, for a complete
   beginner (see the `explain-change` skill).
5. **Showcase quality.** Idiomatic Go and Python, small focused files, no dead code,
   no secrets in the repo (`.env` stays ignored, provide `.env.example`).
6. **No AI attribution in git.** No `Co-Authored-By: Claude` or "Generated with"
   lines in commits or PRs.
7. **Build step by step.** Do one chunk at a time, then stop and let the user ask
   questions before starting the next one.
