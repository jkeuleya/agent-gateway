import json

import pytest

from agenteval.__main__ import EVAL_DIR
from agenteval.cases import load_cases


def test_the_case_file_loads():
    cases = load_cases(EVAL_DIR / "cases.json")
    assert len(cases) == 15
    assert all(c.tags and c.question for c in cases)


@pytest.mark.parametrize(
    "bad, message",
    [
        ([{"id": "a"}, {"id": "a"}], "unique"),
        ([{"id": "a", "expected_facts": []}], "at least one expected fact"),
    ],
)
def test_load_cases_rejects_bad_files(tmp_path, bad, message):
    base = {"tags": ["docs"], "question": "Q?", "expected_facts": ["f"], "expected_sources": []}
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([base | b for b in bad]))
    with pytest.raises(ValueError, match=message):
        load_cases(path)
