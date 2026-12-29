from dataclasses import replace

import pytest

from deal_analyzer import Deal, analyze
from deal_analyzer.cli import main
from deal_analyzer.finance import monthly_payment, what_if

DEAL = Deal(price=400_000, monthly_rent=3_000, interest_rate=0.06)


def test_monthly_payment_matches_published_figure():
    # Standard amortization table value: $100,000 at 6% for 30 years.
    assert monthly_payment(100_000, 0.06, 30) == pytest.approx(599.55, abs=0.01)


def test_payments_bring_the_loan_to_zero():
    balance, payment = 300_000.0, monthly_payment(300_000, 0.07, 15)
    for _ in range(15 * 12):
        balance = balance * (1 + 0.07 / 12) - payment
    assert balance == pytest.approx(0, abs=0.01)


def test_zero_interest_loan():
    assert monthly_payment(120_000, 0, 10) == pytest.approx(1_000)


def test_hand_worked_cash_deal():
    deal = Deal(
        price=200_000, monthly_rent=2_000, interest_rate=0.06,
        down_payment_pct=1, closing_cost_pct=0, property_tax_rate=0.01,
        annual_insurance=1_000, monthly_hoa=50,
        vacancy_pct=0.10, management_pct=0.10, maintenance_pct=0, capex_pct=0,
    )
    result = analyze(deal)
    # Rent 24,000, less 10% vacancy = 21,600, less 10% management = 19,440.
    # Tax is 200,000 x 55% x 1% = 1,100. Insurance 1,000. HOA 600.
    assert result.annual_property_tax == pytest.approx(1_100)
    assert result.net_operating_income == pytest.approx(16_740)
    assert result.cap_rate == pytest.approx(0.0837)
    assert result.cash_on_cash == pytest.approx(0.0837)
    assert result.debt_coverage is None
    assert result.verdict == "good"


def test_break_even_rent_gives_zero_cash_flow():
    rent = analyze(DEAL).break_even_rent
    assert analyze(replace(DEAL, monthly_rent=rent)).monthly_cash_flow == pytest.approx(0, abs=0.01)


@pytest.mark.parametrize(
    ("rent", "verdict"), [(2_000, "skip"), (3_100, "borderline"), (4_500, "good")]
)
def test_verdict_follows_rent(rent, verdict):
    assert analyze(replace(DEAL, monthly_rent=rent)).verdict == verdict


@pytest.mark.parametrize(
    "bad",
    [{"price": 0}, {"interest_rate": 6.5}, {"vacancy_pct": -0.1}, {"vacancy_pct": 1.0},
     {"down_payment_pct": 0, "closing_cost_pct": 0}],
)
def test_bad_inputs_are_rejected(bad):
    with pytest.raises(ValueError):
        replace(DEAL, **bad)


def test_cli_prints_a_verdict(tmp_path, capsys):
    file = tmp_path / "deal.json"
    file.write_text('{"price": 400000, "monthly_rent": 4500, "interest_rate": 0.06}')
    assert main([str(file)]) == 0
    assert "Verdict: GOOD" in capsys.readouterr().out


def test_cli_rejects_unknown_fields(tmp_path):
    file = tmp_path / "deal.json"
    file.write_text('{"price": 400000, "rent": 4500}')
    with pytest.raises(SystemExit):
        main([str(file)])


def test_every_what_if_makes_the_deal_worse():
    base = analyze(DEAL).monthly_cash_flow
    results = what_if(DEAL)
    assert len(results) == 4
    assert all(case.monthly_cash_flow < base for case in results.values())
    # 10% less rent costs 10% of the rent that is left after rent-based costs.
    drop = base - results["Rent is 10% lower"].monthly_cash_flow
    assert drop == pytest.approx(300 * (1 - DEAL.variable_cost_pct))
