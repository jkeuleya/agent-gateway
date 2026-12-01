# ADR 0002: The agent runs documentation search itself

- **Status:** accepted
- **Date:** 2026-12-01

## Context

The agent answers questions about this project with retrieval-augmented
generation (RAG): it looks up passages of the documentation in Postgres +
pgvector and writes its answer from them, citing their source files.

[ADR 0001](0001-bidirectional-grpc-stream.md) says the gateway executes
tools. Retrieval could follow that rule, but it differs from the tools that
ADR has in mind: it reads the agent's own knowledge base (its embedding
model and its database), not an external service.

## Decision

Retrieval is a tool, `search_docs`, that the LLM calls when it needs it,
and the **agent** answers it without involving the gateway
(`agent/src/agent/rag/search.py`):

- When the agent has a retriever, `search_docs` is added to the tools the
  gateway sent. A gateway tool with the same name is rejected
  (`INVALID_ARGUMENT`).
- `SearchingIO` wraps the stream to the gateway. In each batch of tool
  calls, it answers `search_docs` calls locally and forwards the others to
  the gateway; both run at the same time, and results keep the call order.
- A failed search is a tool error the LLM can react to, not a failed run.
- `RunCompleted.citations` lists every passage retrieved during the run,
  without duplicates.

## Alternatives considered

- **The gateway runs `search_docs`**: the gateway would have to call back
  into the agent (or own the embedding model and the database), a circular
  dependency for no gain.
- **Retrieve once before the first turn**: simpler, but the LLM could not
  rephrase a search, search several times, or skip it for questions that do
  not need the docs.

## Consequences

- The gateway does not see these calls, so its metrics and rate limits do
  not cover them. The agent logs each search instead.
- Citations are what the agent read, not only what the answer quoted: a
  conservative, easy-to-check list.
- The agent needs Postgres to start; tests use a fake retriever.
