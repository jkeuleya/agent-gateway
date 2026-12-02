# Evaluation

Does the assistant answer questions about this project correctly? This
harness asks the running gateway 15 test questions through its public API
(`POST /v1/ask`), exactly as a user would, and grades every answer.

## Test cases

[`cases.json`](cases.json) holds the questions, each with the facts a
correct answer must state, checked by hand against the docs, the code and
the git history:

| Tag | Cases | What it checks |
|---|---|---|
| `docs` | 6 | Answers from the indexed documentation (`search_docs`) |
| `code` | 4 | Answers that need the source code (`read_file`) |
| `history` | 2 | Answers that need the commit history (`git_log`) |
| `mixed` | 1 | Code and history together |
| `trap` | 2 | Questions about features that do not exist (WebSockets, Redis): the assistant must say so instead of inventing an answer |

## Grading

| Metric | How |
|---|---|
| `correct` (headline) | A judge model, Claude Sonnet 5.5 (a different model from the agent's Claude Opus 5.5), checks each expected fact against the answer. The answer is correct when every fact is present and none is contradicted. |
| `facts` | Share of the expected facts present: partial credit. |
| `cited` | For `docs` cases: one of the expected documents is among the answer's citations. Checked in code, no judge. |

The judge returns its verdict through structured outputs (a JSON schema),
with one reason per fact, saved with each result. Before the baseline it was
checked on known-bad answers: an empty answer, "I don't know" and a
confidently wrong answer all score 0.

A run the assistant fails (turn limit, deadline) scores 0: from the user's
side, no answer is a wrong answer. Only infrastructure failures (agent
unreachable, judge or network errors, a 300 s ceiling per case) are kept out
of the scores, in `errors.jsonl`.

## Results

Baseline, 2026-12-02, agent on Claude Opus 5.5:

| Metric | Score |
|---|---|
| correct | **12/15 = 80%** (95% CI 55% to 93%) |
| facts | 87% of expected facts present |
| cited | 6/6 docs answers cite an expected document |
| by tag | docs 6/6, history 2/2, trap 2/2, code 2/4, mixed 0/1 |
| cost | $0.75 for the 13 answered runs (agent $0.70, judge $0.05), median 10 s per answer |

What the three failures show:

- **The turn limit is too low for code questions.** `code-tool-timeout` and
  `mixed-timeout-impl` ended with "no final answer after 5 turns": Claude
  kept reading files (several in parallel per turn) and ran out of turns.
- **Text written between tool calls reaches the user.** In
  `code-turn-limit`, Claude's notes from intermediate turns ("Docs don't
  give the default value; check loop.py.") are streamed and glued to the
  final answer, which then contradicts itself. All the facts were there;
  the judge failed it for the contradiction.

The eval also found a documentation error: `docs/architecture.md` said
`read_file` hid symlinks and binary files from directory listings, while the
code only hides `.env` files and `.git` (fixed).

Limits: 15 cases and one attempt each give a wide confidence interval
(about ±20 points), enough to see failures like the ones above but not small
differences between two versions. The gateway reports no token usage for a
failed run, so the cost of the two failed runs is not counted. The agent's
model is recorded from the `--agent-model` flag, since the gateway does not
report it.

## Running it

The full stack must be running (see the main README). Each run calls the
Claude API for the agent and the judge, which is billed: about $0.05 to
$0.09 per question.

```bash
cd eval
uv run python -m agenteval                      # all cases, into runs/baseline/
uv run python -m agenteval --only trap-redis    # some cases
uv run python -m agenteval --variant v1         # a new version, into runs/v1/
uv run python -m agenteval --summary-only       # print the summary again
uv run pytest                                   # the harness's own tests (free)
```

A rerun skips the cases already in `results.jsonl`, so an interrupted run
resumes where it stopped. Each variant directory holds `results.jsonl` (one
graded row per case, with the judge's reasons, tokens and latency),
`traces/` (each question and full answer) and `errors.jsonl`.
`runs/_state.json` declares the metrics for report viewers.
