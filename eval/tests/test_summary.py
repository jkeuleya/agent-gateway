import pytest

from agenteval.summary import cost_usd, summarize, wilson


def row(correct: float, tag: str = "docs", **grade: float) -> dict:
    return {
        "tags": [tag],
        "grade": {"correct": correct, "facts": correct, **grade},
        "model": "claude-opus-5-5",
        "usage": {"input_tokens": 10_000, "output_tokens": 500},
        "latency_s": 4.0,
        "judge_model": "claude-sonnet-5-5",
        "judge_usage": {"input_tokens": 1_000, "output_tokens": 100},
    }


def test_wilson_interval():
    lo, hi = wilson(8, 10)
    assert lo == pytest.approx(0.490, abs=1e-3)
    assert hi == pytest.approx(0.943, abs=1e-3)
    assert wilson(0, 0) == (0.0, 1.0)


def test_cost_uses_the_price_per_million_tokens():
    usage = {"input_tokens": 1_000_000, "output_tokens": 100_000}
    assert cost_usd("claude-opus-5-5", usage) == pytest.approx(4.0 + 2.0)
    assert cost_usd("claude-opus-5-5", None) == 0.0


def test_summarize():
    failed_run = {"tags": ["code"], "grade": {"correct": 0.0, "facts": 0.0},
                  "model": "claude-opus-5-5", "usage": None}
    rows = [row(1.0, cited=1.0), row(0.0, "code"), row(1.0, "code"), failed_run]
    errors = [{"class": "timeout", "model": "claude-opus-5-5", "usage": None}]

    text = summarize(rows, errors)

    assert "4 attempt(s) scored, 1 not scored" in text
    assert "correct: 2/4 = 50% (95% CI 15%-85%)" in text
    assert "cited:   1/1" in text
    assert "by tag:  code 1/3, docs 1/1" in text
    assert "30000 input / 1500 output tokens, median 4.0s" in text
    assert "failed:  1 run(s) ended without an answer" in text
    # Agent: 3 x (0.04 + 0.01) = 0.15; judge: 3 x (0.002 + 0.001) = 0.009.
    assert "cost:    $0.16 (agent $0.15, judge $0.01)" in text
    assert "errors:  timeout 1" in text
