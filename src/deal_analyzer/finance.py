"""The deal math. Plain functions, no AI and no network calls.

The agent will call this module as a tool, so a language model never does
arithmetic itself. Rates are decimals: 0.065 means 6.5%.
"""

from dataclasses import dataclass, fields, replace

# Utah exempts 45% of a primary residence's market value from property tax,
# and long-term rentals count. https://tax.utah.gov/forms-pubs/pub-27
UTAH_TAXABLE_SHARE = 0.55

# Median tax-area rate in Salt Lake County for 2024. Areas run from 0.0082 to
# 0.0211, so replace it with the rate on the property's own tax notice.
SALT_LAKE_COUNTY_MEDIAN_TAX_RATE = 0.010381


@dataclass(frozen=True)
class Deal:
    price: float
    monthly_rent: float
    interest_rate: float

    # Rules of thumb. Override them with real quotes when you have them.
    down_payment_pct: float = 0.25
    loan_years: int = 30
    closing_cost_pct: float = 0.03
    rehab_cost: float = 0.0
    property_tax_rate: float = SALT_LAKE_COUNTY_MEDIAN_TAX_RATE
    taxable_share: float = UTAH_TAXABLE_SHARE
    annual_insurance: float = 1500.0
    monthly_hoa: float = 0.0
    vacancy_pct: float = 0.05
    management_pct: float = 0.08
    maintenance_pct: float = 0.08
    capex_pct: float = 0.05

    def __post_init__(self) -> None:
        for name in ("price", "monthly_rent", "loan_years"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be greater than 0")
        for field in fields(self):
            value = getattr(self, field.name)
            if value < 0:
                raise ValueError(f"{field.name} can't be negative")
            is_rate = field.name.endswith(("_pct", "_rate", "_share"))
            if is_rate and value > 1:
                raise ValueError(f"{field.name} is a decimal: use 0.065 for 6.5%")
        if self.down_payment_pct == 0 and self.closing_cost_pct == 0 and self.rehab_cost == 0:
            raise ValueError("a deal needs some cash invested")
        if self.variable_cost_pct >= 1:
            raise ValueError("rent-based costs add up to 100% of rent or more")

    @property
    def variable_cost_pct(self) -> float:
        """Share of rent lost to vacancy and costs that scale with rent."""
        operating = self.management_pct + self.maintenance_pct + self.capex_pct
        return self.vacancy_pct + (1 - self.vacancy_pct) * operating


@dataclass(frozen=True)
class Analysis:
    cash_invested: float
    monthly_mortgage: float
    annual_property_tax: float
    net_operating_income: float
    monthly_cash_flow: float
    cap_rate: float
    cash_on_cash: float
    debt_coverage: float | None  # None when there is no loan
    break_even_rent: float
    verdict: str
    reasons: tuple[str, ...]


def monthly_payment(principal: float, annual_rate: float, years: int) -> float:
    """Principal and interest on a fixed-rate loan."""
    payments = years * 12
    if annual_rate == 0:
        return principal / payments
    rate = annual_rate / 12
    return principal * rate / (1 - (1 + rate) ** -payments)


def dollars(amount: float) -> str:
    return f"{'-' if amount < 0 else ''}${abs(amount):,.0f}"


def judge(
    cash_flow: float, cash_on_cash: float, debt_coverage: float | None
) -> tuple[str, tuple[str, ...]]:
    """Turn the numbers into good, borderline or skip, with reasons."""
    checks = [
        (cash_flow > 0, f"Cash flow is {dollars(cash_flow)} a month (want above $0)"),
        (cash_on_cash >= 0.06, f"Cash-on-cash return is {cash_on_cash:.1%} (want 6% or more)"),
    ]
    if debt_coverage is not None:
        checks.append(
            (debt_coverage >= 1.2, f"Debt coverage is {debt_coverage:.2f} (want 1.20 or more)")
        )
    reasons = tuple(("[yes] " if ok else "[no]  ") + text for ok, text in checks)
    if all(ok for ok, _ in checks):
        return "good", reasons
    return ("borderline" if cash_flow > 0 else "skip"), reasons


def analyze(deal: Deal) -> Analysis:
    loan = deal.price * (1 - deal.down_payment_pct)
    mortgage = monthly_payment(loan, deal.interest_rate, deal.loan_years)
    cash_invested = (
        deal.price * (deal.down_payment_pct + deal.closing_cost_pct) + deal.rehab_cost
    )

    property_tax = deal.price * deal.taxable_share * deal.property_tax_rate
    fixed_costs = property_tax + deal.annual_insurance + deal.monthly_hoa * 12
    kept_share = 1 - deal.variable_cost_pct

    noi = deal.monthly_rent * 12 * kept_share - fixed_costs
    annual_cash_flow = noi - mortgage * 12
    cash_on_cash = annual_cash_flow / cash_invested
    debt_coverage = noi / (mortgage * 12) if loan else None
    verdict, reasons = judge(annual_cash_flow / 12, cash_on_cash, debt_coverage)

    return Analysis(
        cash_invested=cash_invested,
        monthly_mortgage=mortgage,
        annual_property_tax=property_tax,
        net_operating_income=noi,
        monthly_cash_flow=annual_cash_flow / 12,
        cap_rate=noi / deal.price,
        cash_on_cash=cash_on_cash,
        debt_coverage=debt_coverage,
        break_even_rent=(mortgage + fixed_costs / 12) / kept_share,
        verdict=verdict,
        reasons=reasons,
    )


def what_if(deal: Deal) -> dict[str, Analysis]:
    """Rerun the deal with one thing going wrong at a time."""
    changes = {
        "Rent is 10% lower": {"monthly_rent": deal.monthly_rent * 0.9},
        "Rate is 1 point higher": {"interest_rate": deal.interest_rate + 0.01},
        "Vacancy doubles": {"vacancy_pct": deal.vacancy_pct * 2},
        "Repairs double": {"maintenance_pct": deal.maintenance_pct * 2},
    }
    return {name: analyze(replace(deal, **change)) for name, change in changes.items()}


def closest_good(deal: Deal, field: str, worst: float, best: float, step: int) -> float | None:
    """The smallest change to one input that makes the deal good, or None if none does.

    `worst` and `best` are in steps. Every check moves one way as rent rises or
    price falls, so this can search by halving.
    """

    def good(steps: float) -> bool:
        return analyze(replace(deal, **{field: steps * step})).verdict == "good"

    if not good(best):
        return None
    while abs(best - worst) > 1:
        middle = (best + worst) // 2
        if good(middle):
            best = middle
        else:
            worst = middle
    return float(best * step)


def rent_for_good(deal: Deal) -> float | None:
    """Lowest rent, to the next $10, that passes every check at this price."""
    if analyze(deal).verdict == "good":
        return None
    return closest_good(deal, "monthly_rent", deal.monthly_rent // 10, deal.price // 10, 10)


def price_for_good(deal: Deal) -> float | None:
    """Highest price, to the $1,000 below, that passes every check at this rent."""
    if analyze(deal).verdict == "good" or deal.price <= 1_000:
        return None
    return closest_good(deal, "price", deal.price // 1_000 + 1, 1, 1_000)
