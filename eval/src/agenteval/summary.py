"""Summarize a variant's results: scores with confidence intervals, tokens, cost."""

import math
from collections import defaultdict
from statistics import median
from typing import Any

# First-party API prices in dollars per million tokens: (input, output).
PRICES = {
    "claude-opus-5-5": (4.0, 20.0),
    "claude-sonnet-5-5": (2.0, 10.0),
}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval of a pass rate k/n (Wilson score interval)."""
    if n == 0:
        return 0.0, 1.0
    p = k / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, center - half), min(1.0, center + half)


def cost_usd(model: str, usage: dict[str, int] | None) -> float:
    if not usage:
        return 0.0
    price_in, price_out = PRICES[model]
    return (usage["input_tokens"] * price_in + usage["output_tokens"] * price_out) / 1e6


def summarize(rows: list[dict[str, Any]], errors: list[dict[str, Any]]) -> str:
    n = len(rows)
    passed = sum(r["grade"]["correct"] for r in rows)
    lo, hi = wilson(int(passed), n)
    lines = [f"{n} attempt(s) scored, {len(errors)} not scored"]
    if n:
        lines.append(
            f"correct: {passed:.0f}/{n} = {passed / n:.0%} (95% CI {lo:.0%}-{hi:.0%})"
        )
        facts = sum(r["grade"]["facts"] for r in rows) / n
        lines.append(f"facts:   {facts:.0%} of expected facts present")
        cited = [r["grade"]["cited"] for r in rows if "cited" in r["grade"]]
        if cited:
            lines.append(f"cited:   {sum(cited):.0f}/{len(cited)} docs answers cite an expected doc")

        by_tag: dict[str, list[float]] = defaultdict(list)
        for r in rows:
            by_tag[r["tags"][0]].append(r["grade"]["correct"])
        lines.append("by tag:  " + ", ".join(
            f"{tag} {sum(v):.0f}/{len(v)}" for tag, v in sorted(by_tag.items())
        ))

        answered = [r for r in rows if r["usage"]]
        failed = n - len(answered)
        if answered:
            tokens_in = sum(r["usage"]["input_tokens"] for r in answered)
            tokens_out = sum(r["usage"]["output_tokens"] for r in answered)
            latency = median(r["latency_s"] for r in answered)
            lines.append(
                f"agent:   {tokens_in} input / {tokens_out} output tokens,"
                f" median {latency:.1f}s per answer"
            )
        if failed:
            lines.append(f"failed:  {failed} run(s) ended without an answer (cost not reported)")

    agent = sum(cost_usd(r["model"], r["usage"]) for r in [*rows, *errors])
    judge = sum(cost_usd(r["judge_model"], r["judge_usage"]) for r in rows if "judge_model" in r)
    lines.append(f"cost:    ${agent + judge:.2f} (agent ${agent:.2f}, judge ${judge:.2f})")
    if errors:
        by_class: dict[str, int] = defaultdict(int)
        for e in errors:
            by_class[e["class"]] += 1
        lines.append("errors:  " + ", ".join(f"{c} {k}" for c, k in sorted(by_class.items())))
    return "\n".join(lines)
