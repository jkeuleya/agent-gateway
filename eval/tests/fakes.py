"""Fakes for the judge's Anthropic client and for verdicts."""

import json
from types import SimpleNamespace
from typing import Any

from agenteval.cases import Case
from agenteval.judge import Verdict


def case(**overrides: Any) -> Case:
    fields = {
        "id": "c1",
        "tags": ("docs",),
        "question": "Which model embeds the docs?",
        "expected_facts": ("bge-small", "no API key"),
        "expected_sources": ("README.md",),
    }
    return Case(**(fields | overrides))


def verdict(facts: list[bool], contradicts: bool = False) -> Verdict:
    return Verdict(
        facts=facts,
        reasons=[f"reason {i}" for i in range(len(facts))],
        contradicts=contradicts,
        contradiction="it says the opposite" if contradicts else "",
        model="claude-sonnet-5-5",
        usage={"input_tokens": 100, "output_tokens": 20},
    )


class FakeAnthropic:
    """Answers every judge request with the given JSON payload."""

    def __init__(self, payload: dict[str, Any], stop_reason: str = "end_turn") -> None:
        self.requests: list[dict[str, Any]] = []
        self._payload = payload
        self._stop_reason = stop_reason
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    async def _create(self, **request: Any) -> SimpleNamespace:
        self.requests.append(request)
        return SimpleNamespace(
            stop_reason=self._stop_reason,
            model=request["model"],
            content=[SimpleNamespace(type="text", text=json.dumps(self._payload))],
            usage=SimpleNamespace(input_tokens=300, output_tokens=40),
        )


class FakeJudge:
    """Returns a fixed verdict, or raises the given error."""

    def __init__(self, result: Verdict | Exception) -> None:
        self._result = result

    async def grade(self, case: Case, answer: str) -> Verdict:
        if isinstance(self._result, Exception):
            raise self._result
        return self._result
