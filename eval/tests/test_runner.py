import asyncio
import json

import httpx

from agenteval.gateway import Answer, RunError
from agenteval.judge import JudgeError
from agenteval.runner import Runner, Settings, read_jsonl

from fakes import FakeJudge, case, verdict

USAGE = {"input_tokens": 2000, "output_tokens": 200}


def answer(text: str = "bge-small, no key") -> Answer:
    return Answer("RUN1", text, [{"source": "README.md", "snippet": "x"}], USAGE, 1.5)


def runner(tmp_path, ask, judge=None, **settings) -> Runner:
    judge = judge or FakeJudge(verdict([True, True]))
    return Runner(ask, judge, Settings(tmp_path, "claude-opus-5-5", **settings))


async def test_run_writes_a_graded_row_and_a_trace(tmp_path):
    async def ask(question):
        return answer()

    await runner(tmp_path, ask).run([case()])

    [row] = read_jsonl(tmp_path / "results.jsonl")
    assert row["prompt_id"] == "c1" and row["rep"] == 0 and row["status"] == "ok"
    assert row["grade"] == {"correct": 1.0, "facts": 1.0, "cited": 1.0}
    assert row["usage"] == USAGE and row["model"] == "claude-opus-5-5"
    assert row["judge_model"] == "claude-sonnet-5-5"
    assert row["meta"] == {"run_id": "RUN1", "cited_sources": ["README.md"]}
    trace = json.loads((tmp_path / "traces" / "c1_rep0.json").read_text())
    assert trace[1] == {"role": "assistant", "content": "bge-small, no key"}


async def test_run_skips_attempts_already_recorded(tmp_path):
    asked = []

    async def ask(question):
        asked.append(question)
        return answer()

    await runner(tmp_path, ask, reps=2).run([case()])
    await runner(tmp_path, ask, reps=3).run([case()])

    assert len(asked) == 3  # reps 0 and 1, then only rep 2
    assert [r["rep"] for r in read_jsonl(tmp_path / "results.jsonl")] == [0, 1, 2]


async def test_a_failed_run_counts_as_a_wrong_answer(tmp_path):
    async def turn_limit(question):
        raise RunError("the run failed")

    await runner(tmp_path, turn_limit).run([case()])

    [row] = read_jsonl(tmp_path / "results.jsonl")
    assert row["grade"] == {"correct": 0.0, "facts": 0.0, "cited": 0.0}
    assert row["usage"] is None and row["meta"] == {"failure": "the run failed"}
    assert read_jsonl(tmp_path / "errors.jsonl") == []


async def test_infrastructure_failures_go_to_errors_not_results(tmp_path):
    async def unavailable(question):
        raise RunError("the agent is unavailable")

    async def unreachable(question):
        raise httpx.ConnectError("connection refused")

    async def slow(question):
        await asyncio.sleep(10)

    async def ok(question):
        return answer()

    await runner(tmp_path, unavailable).run([case(id="a")])
    await runner(tmp_path, unreachable).run([case(id="b")])
    await runner(tmp_path, slow, timeout_s=0.01).run([case(id="c")])
    await runner(tmp_path, ok, FakeJudge(JudgeError("bad verdict"))).run([case(id="d")])

    assert read_jsonl(tmp_path / "results.jsonl") == []
    errors = {e["prompt_id"]: e for e in read_jsonl(tmp_path / "errors.jsonl")}
    assert {k: e["class"] for k, e in errors.items()} == {
        "a": "agent_unavailable", "b": "harness_error", "c": "timeout", "d": "judge_error",
    }
    # The judge failed after a billed answer: its usage is kept for the cost.
    assert errors["d"]["usage"] == USAGE and errors["a"]["usage"] is None


async def test_a_failed_attempt_runs_again_next_time(tmp_path):
    async def run_error(question):
        raise RunError("the agent is unavailable")

    async def ok(question):
        return answer()

    await runner(tmp_path, run_error).run([case()])
    await runner(tmp_path, ok).run([case()])

    assert len(read_jsonl(tmp_path / "results.jsonl")) == 1
