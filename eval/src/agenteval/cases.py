"""Test cases: a question and the facts a correct answer must state."""

import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Case:
    id: str
    tags: tuple[str, ...]
    question: str
    expected_facts: tuple[str, ...]
    # Docs a good answer cites; empty when the answer comes from code or git.
    expected_sources: tuple[str, ...]


def load_cases(path: Path) -> list[Case]:
    cases = [
        Case(
            id=raw["id"],
            tags=tuple(raw["tags"]),
            question=raw["question"],
            expected_facts=tuple(raw["expected_facts"]),
            expected_sources=tuple(raw["expected_sources"]),
        )
        for raw in json.loads(path.read_text())
    ]
    ids = [c.id for c in cases]
    if len(set(ids)) != len(ids):
        raise ValueError("case ids must be unique")
    if any(not c.expected_facts for c in cases):
        raise ValueError("every case needs at least one expected fact")
    return cases
