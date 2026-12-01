---
name: commit-chunk
description: Commit a finished logical chunk of work with a clean, conventional commit. Use when a coherent unit (a feature, a service skeleton, a config, a test suite) is complete and working.
---

# Commit a logical chunk

This repository is a portfolio showcase: recruiters will read the git history.
The history must tell a clear story of how the project was built.

## When to commit
- One commit = one logical unit that makes sense alone (e.g. "gRPC contract",
  "RAG ingestion pipeline", "rate limiting middleware").
- Not one commit per file, not one commit per tiny edit, not everything at once.
- Only commit code that builds and whose tests pass.

## Tests are mandatory
Every chunk that adds or changes behavior ships with automated tests in the
same commit. No exceptions, even for small changes.
- New code: tests for the normal path **and** the error paths (invalid
  input, limits, failures of dependencies).
- Bug fix: first a test that reproduces the bug, then the fix.
- Tests run offline and for free: fake external services (LLM, network,
  database) with in-repo fakes, unless the test is explicitly an
  integration test that the README documents how to run.
- Go: `go test ./...` next to the code (`*_test.go`). Python: `pytest`
  in `agent/tests/`.
- Only config or docs changes may skip tests; say so explicitly to the user.

## How
0. Make sure the docs are up to date (`update-docs` skill); they go in the
   same commit as the code they describe.
1. Run `git status` and `git diff` to review what will be committed.
2. Run the relevant build/lint/tests (`go build ./...`, `go test ./...`,
   `pytest`, etc.) for the touched parts.
3. Stage only the files of this chunk (`git add <paths>`, never blindly `git add -A`).
   Never stage secrets (`.env`, keys, credentials).
4. Write a Conventional Commits message, in English:
   ```
   <type>(<scope>): <short imperative summary, max 72 chars>

   <body: what and why, wrapped at 72 chars>
   ```
   Types: `feat`, `fix`, `refactor`, `test`, `docs`, `build`, `ci`, `chore`.
   Scopes: `gateway` (Go), `agent` (Python), `rag`, `eval`, `proto`, `infra`, `docs`.
   **No AI attribution**: never add `Co-Authored-By: Claude` or any
   "Generated with" line. The user is the sole author.
5. Tell the user the commit hash and message, and why this was a good cut point.
