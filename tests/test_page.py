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


def test_includes_the_plain_english_explanation_written_without_ai():
    result = run()
    explanation = result["explanation"]
    assert explanation["verdict"] == result["analysis"]["verdict"]
    assert not any(point["by_model"] for point in [explanation["summary"], *explanation["points"]])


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
