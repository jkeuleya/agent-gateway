"""Turn a judge verdict and the answer's citations into scores."""

from agenteval.cases import Case
from agenteval.judge import Verdict


def grade(case: Case, verdict: Verdict, citations: list[dict[str, str]]) -> dict[str, float]:
    """Scores between 0 and 1:

    - correct: every expected fact is present and none is contradicted;
    - facts: the share of expected facts present;
    - cited: one of the expected docs is cited (only for cases that expect one).
    """
    scores = {
        "correct": float(all(verdict.facts) and not verdict.contradicts),
        "facts": sum(verdict.facts) / len(verdict.facts),
    }
    if case.expected_sources:
        cited = {c["source"] for c in citations}
        scores["cited"] = float(bool(cited & set(case.expected_sources)))
    return scores


def explain(verdict: Verdict) -> str:
    """The judge's reasons, one line per fact."""
    lines = [
        f"{'ok' if present else 'MISSING'}: {reason}"
        for present, reason in zip(verdict.facts, verdict.reasons, strict=True)
    ]
    if verdict.contradicts:
        lines.append(f"CONTRADICTION: {verdict.contradiction}")
    return "\n".join(lines)
