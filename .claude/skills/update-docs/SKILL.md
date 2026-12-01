---
name: update-docs
description: Keep the project documentation in sync with the code. Use whenever code, configuration, architecture, or commands change, before committing the chunk.
---

# Update the documentation

Documentation is part of the showcase: it must always match the code.
Readers are recruiters and engineers discovering the project.

## Where docs live
- `README.md`: what the project is, architecture diagram, quickstart
  (how to run it), project status. Keep it short and scannable.
- `docs/architecture.md`: components, how they talk (HTTP/SSE, gRPC),
  data flow of a request, storage.
- `docs/adr/NNNN-title.md`: one Architecture Decision Record per significant
  choice (context, decision, alternatives, consequences). Never rewrite an
  accepted ADR; supersede it with a new one.
- `<service>/README.md` (e.g. `gateway/`, `agent/`): how to build, run,
  test, and configure that service.

Create a file only when there is real content for it.

## Rules
- After each change, check which docs it affects and update them in the
  same chunk, so docs and code land in the same commit.
- **Always check `README.md`**: if the change affects features, architecture,
  setup, commands, or project status, update it. It is the first thing
  a recruiter reads.
- **Maintain `CLAUDE.md`** too: when the project structure, commands, or
  conventions change, update it so future sessions start with accurate
  context. Keep it short (rules + key facts, not a copy of the docs).
- Document behavior and usage, not line-by-line code (that is for code comments).
- Commands in docs must be copy-pasteable and actually work.
- Remove documentation for anything that was removed. No stale sections.
- English only.
