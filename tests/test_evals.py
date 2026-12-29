import json
import sys
from pathlib import Path

import pytest

EVALS = Path(__file__).parent.parent / "evals"
sys.path.insert(0, str(EVALS))

from run import baseline, evaluate, grade  # noqa: E402

CASES = json.loads((EVALS / "listings.json").read_text())


@pytest.mark.parametrize("case", CASES, ids=lambda case: case["id"])
def test_a_perfect_answer_scores_perfectly(case):
    # Catches bad labels, and answers our own checks would wrongly reject.
    from deal_analyzer.listing import read_listing

    listing = read_listing(case["text"], lambda *_: json.dumps(case["expected"]))
    assert {name: getattr(listing, name) for name in case["expected"]} == case["expected"]
    assert listing.rejected == ()


def test_grade():
    assert grade(3, 3.0) == "right"
    assert grade(None, None) == "right"
    assert grade("9 A St", "9 a st") == "right"
    assert grade(3, None) == "missed"
    assert grade(None, 3) == "wrong"


def test_baseline_leaves_room_to_improve():
    rows = evaluate(baseline)
    right = sum(row["result"] == "right" for row in rows) / len(rows)
    assert 0.5 < right < 1


def test_unreadable_replies_count_as_blanks():
    replies = iter(["not json", *[json.dumps(case["expected"]) for case in CASES[1:]]])
    rows = evaluate(lambda *_: next(replies))
    assert len(rows) == len(CASES) * 11
    assert {row["case"] for row in rows if row["result"] == "missed"} == {CASES[0]["id"]}


def test_no_score_when_everything_fails():
    with pytest.raises(SystemExit):
        evaluate(lambda *_: "not json")
