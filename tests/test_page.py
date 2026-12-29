import json

import pytest

from deal_analyzer import page
from deal_analyzer.finance import Deal, analyze

INPUTS = {
    "price": 415_000, "zip_code": "84106", "beds": 3, "units": None, "monthly_hoa": 180,
    "rent": None, "interest_rate": 0.0721, "down_payment_pct": 0.25,
}


def run(**changes):
    return json.loads(page.evaluate(json.dumps(INPUTS | changes)))


def test_matches_the_command_line_math():
    result = run()
    expected = analyze(Deal(415_000, 2_100, 0.0721, monthly_hoa=180))
    assert result["rent"] == 2_100
    assert result["analysis"]["monthly_cash_flow"] == pytest.approx(expected.monthly_cash_flow)
    assert result["analysis"]["verdict"] == expected.verdict
    assert len(result["what_if"]) == 4 and set(result["range"]) == {"low", "high"}


def test_your_own_rent_replaces_the_estimate():
    result = run(rent=2_600, zip_code=None)
    assert result["rent"] == 2_600 and result["estimate"] is None and "range" not in result


@pytest.mark.parametrize("rent", [1_500, 2_100, 6_000])
def test_cash_flow_is_zero_at_the_break_even_price(rent):
    price = run(rent=rent)["break_even_price"]
    assert run(rent=rent, price=price)["analysis"]["monthly_cash_flow"] == pytest.approx(0, abs=1e-6)


def test_no_price_works_when_rent_does_not_cover_fixed_costs():
    assert run(rent=200)["break_even_price"] is None


@pytest.mark.parametrize(
    ("missing", "message"),
    [("price", "no price"), ("zip_code", "enter the rent yourself"), ("interest_rate", "interest")],
)
def test_missing_inputs_say_what_to_add(missing, message):
    with pytest.raises(ValueError, match=message):
        run(**{missing: None})


def test_read_still_rejects_made_up_numbers():
    answer = json.dumps({"price": 415_000, "current_rent": 9_999})
    listing = json.loads(page.read("Asking $415,000", answer))
    assert listing["price"] == 415_000 and listing["current_rent"] is None
    assert listing["rejected"] == ["current_rent"]
