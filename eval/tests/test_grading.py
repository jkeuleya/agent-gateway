from agenteval.grading import explain, grade

from fakes import case, verdict

CITES_README = [{"source": "README.md", "snippet": "..."}]


def test_all_facts_present_is_correct():
    assert grade(case(), verdict([True, True]), CITES_README) == {
        "correct": 1.0, "facts": 1.0, "cited": 1.0,
    }


def test_a_missing_fact_is_not_correct_but_counts_partially():
    scores = grade(case(), verdict([True, False]), [])
    assert scores == {"correct": 0.0, "facts": 0.5, "cited": 0.0}


def test_a_contradiction_is_not_correct():
    scores = grade(case(), verdict([True, True], contradicts=True), CITES_README)
    assert scores["correct"] == 0.0
    assert scores["facts"] == 1.0


def test_cited_is_only_scored_when_a_doc_is_expected():
    scores = grade(case(expected_sources=()), verdict([True, True]), [])
    assert "cited" not in scores


def test_explain_lists_each_fact_and_the_contradiction():
    text = explain(verdict([True, False], contradicts=True))
    assert text == (
        "ok: reason 0\nMISSING: reason 1\nCONTRADICTION: it says the opposite"
    )
