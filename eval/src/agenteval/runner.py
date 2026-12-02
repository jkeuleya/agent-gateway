"""Run every case through the gateway, grade it and record the results.

One variant directory holds:
- results.jsonl: one graded row per (case, rep), written as each one finishes;
- traces/<id>_rep<k>.json: the question and the full answer;
- errors.jsonl: attempts that produced nothing to grade, with their cause.

A run the assistant itself failed (turn limit, deadline) is a scored row with
every score at 0: from the user's side, no answer is a wrong answer. Only
infrastructure failures go to errors.jsonl and stay out of the scores.
Rerunning skips the (case, rep) pairs already in results.jsonl.
"""

import asyncio
import json
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anthropic
import httpx

from agenteval.cases import Case
from agenteval.gateway import Answer, RunError
from agenteval.grading import explain, grade
from agenteval.judge import Judge, JudgeError


@dataclass(frozen=True)
class Settings:
    out_dir: Path
    agent_model: str  # what the agent runs; the gateway does not report it
    reps: int = 1
    concurrency: int = 4
    timeout_s: float = 300  # per attempt, answer and grading together


class Runner:
    def __init__(
        self, ask: Callable[[str], Awaitable[Answer]], judge: Judge, settings: Settings
    ) -> None:
        self._ask = ask
        self._judge = judge
        self._s = settings
        self._results = settings.out_dir / "results.jsonl"
        self._errors = settings.out_dir / "errors.jsonl"

    async def run(self, cases: list[Case]) -> None:
        (self._s.out_dir / "traces").mkdir(parents=True, exist_ok=True)
        done = {(r["prompt_id"], r["rep"]) for r in read_jsonl(self._results)}
        todo = [
            (case, rep)
            for case in cases
            for rep in range(self._s.reps)
            if (case.id, rep) not in done
        ]
        slots = asyncio.Semaphore(self._s.concurrency)

        async def attempt(case: Case, rep: int) -> None:
            async with slots:
                await self._attempt(case, rep)

        await asyncio.gather(*(attempt(case, rep) for case, rep in todo))

    async def _attempt(self, case: Case, rep: int) -> None:
        answer = None
        try:
            async with asyncio.timeout(self._s.timeout_s):
                answer = await self._ask(case.question)
                verdict = await self._judge.grade(case, answer.text)
        except TimeoutError:
            self._fail(case, rep, "timeout", f"no result after {self._s.timeout_s}s", answer)
        except RunError as err:
            if err.infrastructure:
                self._fail(case, rep, "agent_unavailable", str(err), answer)
            else:
                self._record_failed_run(case, rep, str(err))
        except JudgeError as err:
            self._fail(case, rep, "judge_error", str(err), answer)
        except (httpx.HTTPError, anthropic.APIError) as err:
            self._fail(case, rep, "harness_error", repr(err), answer)
        else:
            scores = grade(case, verdict, answer.citations)
            self._write_trace(case, rep, answer.text)
            self._write_row(case, rep, scores, explain(verdict), {
                "usage": answer.usage,
                "latency_s": answer.latency_s,
                "judge_model": verdict.model,
                "judge_usage": verdict.usage,
                "meta": {
                    "run_id": answer.run_id,
                    "cited_sources": sorted({c["source"] for c in answer.citations}),
                },
            })

    def _record_failed_run(self, case: Case, rep: int, message: str) -> None:
        # The gateway reports no usage for a failed run: its cost is unknown.
        scores = {"correct": 0.0, "facts": 0.0}
        if case.expected_sources:
            scores["cited"] = 0.0
        self._write_trace(case, rep, f"[run failed: {message}]")
        self._write_row(case, rep, scores, f"the run failed: {message}", {
            "usage": None,
            "meta": {"failure": message},
        })

    def _write_row(
        self, case: Case, rep: int, scores: dict[str, float], why: str,
        extra: dict[str, Any],
    ) -> None:
        append_jsonl(self._results, {
            "prompt_id": case.id,
            "rep": rep,
            "prompt": case.question,
            "tags": list(case.tags),
            "status": "ok",
            "grade": scores,
            "explanation": {"correct": why},
            "model": self._s.agent_model,
            **extra,
        })
        print(f"{case.id} rep {rep}: correct={scores['correct']:.0f}", file=sys.stderr)

    def _fail(
        self, case: Case, rep: int, cls: str, detail: str, answer: Answer | None
    ) -> None:
        append_jsonl(self._errors, {
            "prompt_id": case.id,
            "rep": rep,
            "class": cls,
            "detail": detail,
            "model": self._s.agent_model,
            "usage": answer.usage if answer else None,
        })
        print(f"{case.id} rep {rep}: {cls}: {detail}", file=sys.stderr)

    def _write_trace(self, case: Case, rep: int, answer: str) -> None:
        trace = [
            {"role": "user", "content": case.question},
            {"role": "assistant", "content": answer},
        ]
        path = self._s.out_dir / "traces" / f"{case.id}_rep{rep}.json"
        path.write_text(json.dumps(trace, indent=2) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line]


def append_jsonl(path: Path, row: dict[str, Any]) -> None:
    with path.open("a") as f:
        f.write(json.dumps(row) + "\n")
