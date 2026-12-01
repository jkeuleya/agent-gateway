---
name: explain-change
description: Explain every file created or modified in this project. Use after each file creation or edit, before moving on.
---

# Explain a change

The user is a **senior backend developer** who is a **beginner in Go and Python**.
They know HTTP, databases, concurrency, APIs, and architecture well.
They do not yet know Go or Python syntax, idioms, tooling, or ecosystems.

After each file you create or modify, explain:

1. **Why** this file exists and its role in the architecture (one or two sentences).
2. **How** it works: walk through the important parts of the code.
3. **Language specifics**: explain every Go or Python construct that is new or
   non-obvious (e.g. goroutines, channels, `defer`, interfaces, error returns,
   decorators, `async/await`, type hints, `__init__.py`, modules/packages).
   Compare with concepts a backend dev already knows (Java, Node, C#, etc.)
   when it helps.
4. **Design choice**: mention any trade-off or alternative you rejected, briefly.

Guidelines:
- Do not explain general backend concepts the user already masters.
- Quote short code snippets when explaining; do not re-paste the whole file.
- Keep it focused: thorough on language and design, short on the obvious.
- For a modification, explain only what changed and why.
