---
name: explain-change
description: Explain every file created or modified in this project. Use after each file creation or edit, before moving on.
---

# Explain a change

## Who the user is
The user is a **complete beginner** in everything this project uses: Go,
Python, gRPC, Protocol Buffers, code generation, package managers, LLMs,
agents, RAG, Docker, observability tooling. Assume no prior knowledge of
these terms. They want to learn, step by step.

## Language
- Explanations in chat are written **in French**.
- Code, comments, docs, commit messages, and file names stay in English
  (see `CLAUDE.md`). Quote them as they are, then explain them in French.

## Pace
- Go slowly. Big picture first, details after.
- Introduce **one new concept at a time**, and define every technical term
  the first time it appears (a short "c'est quoi ?" in plain words).
- Use everyday analogies before technical comparisons.
- Prefer several short sections over one dense block. If a change touches
  many files, group them by purpose and explain the groups in a logical order
  (what we are building → why → how).
- End with a short recap ("ce qu'il faut retenir") and invite questions.

## For each file created or modified, explain
1. **But**: why this file exists and what problem it solves, in plain words.
2. **Place dans le projet**: where it fits in the overall architecture.
3. **Fonctionnement**: walk through the important parts, quoting short
   snippets (never re-paste the whole file).
4. **Spécificités du langage / de l'outil**: explain every syntax element,
   keyword, or tool behavior that appears, as if seen for the first time.
5. **Choix de conception**: the trade-off made and the alternative rejected,
   in simple terms.

For a modification, explain only what changed and why.
