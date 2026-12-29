import json
from dataclasses import replace

import pytest

from deal_analyzer.cli import main
from deal_analyzer.explain import explain, find_problem, gather_facts
from deal_analyzer.finance import Deal, analyze, price_for_good, rent_for_good
from deal_analyzer.listing import ListingError

SKIP = Deal(price=560_000, monthly_rent=3_600, interest_rate=0.065, annual_insurance=1_800)
BORDERLINE = Deal(price=300_000, monthly_rent=2_600, interest_rate=0.065)
GOOD = Deal(price=300_000, monthly_rent=2_900, interest_rate=0.065)
DEALS = [
    SKIP,
    BORDERLINE,
    GOOD,
    replace(SKIP, monthly_hoa=200),
    replace(GOOD, down_payment_pct=1),  # no mortgage
    Deal(price=50_000, monthly_rent=100, interest_rate=0.06, annual_insurance=9_000),
]


def fact(deal, name):
    return next(fact for fact in gather_facts(deal) if fact.name == name)


def writes(deal, **changes):
    """A stand-in model that repeats Python's wording, except for `changes`."""
    answer = {fact.name: fact.plain for fact in gather_facts(deal)} | changes
    return lambda instructions, facts, schema: json.dumps(answer)


@pytest.mark.parametrize("deal, verdict", [(SKIP, "skip"), (BORDERLINE, "borderline"), (GOOD, "good")])
def test_the_explanation_gives_the_verdict_from_the_math(deal, verdict):
    result = explain(deal)
    assert result.verdict == analyze(deal).verdict == verdict
    assert verdict in result.summary.text


def test_the_numbers_match_a_hand_check():
    text = {point.name: point.text for point in explain(SKIP).points}
    # 3,600 - 1,314 - 2,655 = -369, the cash flow in the README example.
    assert all(n in text["cash_flow"] for n in ("$3,600", "$1,314", "$2,655", "$369"))
    assert "$156,800" in text["return"] and "lose 2.8%" in text["return"]
    assert "$0.86" in text["debt_coverage"]


@pytest.mark.parametrize("deal", DEALS)
def test_pythons_own_wording_passes_the_checks_the_model_faces(deal):
    for item in gather_facts(deal):
        assert find_problem(item.plain, item) is None, item.plain


@pytest.mark.parametrize(
    "name, text, problem",
    [
        ("cash_flow", "You'd be $369 short, about $4,428 a year.", "number not in the facts"),
        ("cash_flow", "You'd be $369 short, so rent covers half of it.", "number not in the facts"),
        ("cash_flow", "You'd be $369K short.", "number not in the facts"),
        ("cash_flow", "You'd make a profit of $369 a month.", "sounds positive"),
        ("cash_flow", "You'd have $369 left over each month.", "sounds positive"),
        ("cash_flow", "You'd lose money every month.", "left out $369"),
        ("cash_flow", "", "blank"),
        ("cash_flow", None, "blank"),
        ("cash_flow", "You'd be $369 short. " * 30, "too long"),
        ("return", "You'd lose $2.8 a year.", "number not in the facts"),
        # The right number under the wrong heading.
        ("debt_coverage", "It earns $369 for every $1 of mortgage, short of $1.20.", "number not"),
        ("summary", "This is a good deal, even if you'd be $369 short.", "wrong verdict"),
        ("summary", "You'd be $369 short every month.", "leaves out the verdict"),
    ],
)
def test_bad_model_sentences_are_caught(name, text, problem):
    assert problem in find_problem(text, fact(SKIP, name))


def test_a_gain_cant_be_called_a_loss():
    assert "sounds negative" in find_problem("You'd lose $487 a month.", fact(GOOD, "cash_flow"))


def test_only_the_bad_sentence_is_replaced():
    good = "You'd be $369 short each month, because rent doesn't cover the mortgage."
    result = explain(SKIP, writes(SKIP, cash_flow=good, risk="You could lose $9,999."))
    points = {point.name: point for point in result.points}
    assert points["cash_flow"].by_model and points["cash_flow"].text == good
    assert not points["risk"].by_model
    assert points["risk"].text == fact(SKIP, "risk").plain
    assert "$9999" in points["risk"].problem


def test_the_model_never_sees_the_listing_or_does_math():
    seen = []

    def model(instructions, facts, schema):
        seen.append(facts)
        return "{}"

    explain(SKIP, model)
    assert "$369 a month short" in seen[0]


@pytest.mark.parametrize("reply", ["not json", "[1, 2]"])
def test_an_unusable_reply_still_gives_an_explanation(reply):
    result = explain(SKIP, lambda *_: reply)
    assert result.model_error
    assert result.summary == explain(SKIP).summary
    assert result.points == explain(SKIP).points


def test_no_model_running_still_gives_an_explanation(tmp_path, capsys):
    def offline(*_):
        raise ListingError("Can't reach Ollama.")

    file = tmp_path / "deal.json"
    file.write_text('{"price": 400000, "monthly_rent": 2000, "interest_rate": 0.06}')
    assert main([str(file), "--explain"], offline) == 0
    out = capsys.readouterr().out
    assert "This one is a skip" in out and "Can't reach Ollama." in out


@pytest.mark.parametrize("deal", [SKIP, BORDERLINE, replace(SKIP, monthly_hoa=200)])
def test_the_rent_and_price_for_a_good_deal_are_right_at_the_edge(deal):
    rent, price = rent_for_good(deal), price_for_good(deal)
    assert analyze(replace(deal, monthly_rent=rent)).verdict == "good"
    assert analyze(replace(deal, monthly_rent=rent - 10)).verdict != "good"
    assert analyze(replace(deal, price=price)).verdict == "good"
    assert analyze(replace(deal, price=price + 1_000)).verdict != "good"


def test_when_no_price_works_it_says_only_what_does():
    hopeless = DEALS[-1]
    assert price_for_good(hopeless) is None
    text = explain(hopeless).points[-1].text
    assert "rent of about" in text and "price of" not in text


def test_a_near_miss_doesnt_round_up_to_the_target():
    # Rent $1 below the lowest one that passes.
    low, high = 2_600.0, 2_900.0
    while high - low > 0.01:
        middle = (low + high) / 2
        if analyze(replace(GOOD, monthly_rent=middle)).verdict == "good":
            high = middle
        else:
            low = middle
    points = explain(replace(GOOD, monthly_rent=low)).points
    missed = [point.text for point in points if point.passed is False]
    assert missed and all("6.0%" not in text and "earns $1.20" not in text for text in missed)
