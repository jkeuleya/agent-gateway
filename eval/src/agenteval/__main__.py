"""Run the evaluation against a running gateway: `uv run python -m agenteval`.

Each run calls the Claude API (the agent and the judge), which is billed.
Credentials are resolved by the Anthropic SDK, like the agent's.
"""

import argparse
import asyncio
import functools
import re
from pathlib import Path

import anthropic
import httpx

from agenteval.cases import load_cases
from agenteval.gateway import ask
from agenteval.judge import JUDGE_MODEL, Judge
from agenteval.runner import Runner, Settings, read_jsonl
from agenteval.summary import summarize

EVAL_DIR = Path(__file__).resolve().parents[2]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="agenteval", description=__doc__)
    parser.add_argument("--variant", default="baseline", help="baseline, v1, v2...")
    parser.add_argument("--only", help="comma-separated case ids (default: all)")
    parser.add_argument("--reps", type=int, default=1, help="attempts per case")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--gateway", default="http://127.0.0.1:8080")
    parser.add_argument("--agent-model", default="claude-opus-5-5",
                        help="the model the agent runs, recorded for cost")
    parser.add_argument("--judge-model", default=JUDGE_MODEL)
    parser.add_argument("--summary-only", action="store_true",
                        help="print the summary of existing results, run nothing")
    args = parser.parse_args()
    if not re.fullmatch(r"baseline|v[0-9]+", args.variant):
        parser.error("--variant must be baseline or v<N>")
    return args


async def main() -> None:
    args = parse_args()
    out_dir = EVAL_DIR / "runs" / args.variant
    if not args.summary_only:
        cases = load_cases(EVAL_DIR / "cases.json")
        if args.only:
            wanted = set(args.only.split(","))
            cases = [c for c in cases if c.id in wanted]
            if missing := wanted - {c.id for c in cases}:
                raise SystemExit(f"unknown case ids: {', '.join(sorted(missing))}")
        settings = Settings(out_dir, args.agent_model, args.reps, args.concurrency)
        # No client-side timeout on the stream: the runner bounds each attempt.
        timeout = httpx.Timeout(None, connect=5)
        async with httpx.AsyncClient(base_url=args.gateway, timeout=timeout) as http:
            judge = Judge(anthropic.AsyncAnthropic(), args.judge_model)
            await Runner(functools.partial(ask, http), judge, settings).run(cases)
    print(summarize(read_jsonl(out_dir / "results.jsonl"), read_jsonl(out_dir / "errors.jsonl")))


if __name__ == "__main__":
    asyncio.run(main())
