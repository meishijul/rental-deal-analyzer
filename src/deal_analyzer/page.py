"""What the web page calls. It runs in the visitor's browser through Pyodide.

Everything goes in and out as JSON text, so the page has no math of its own.
"""

import json
from dataclasses import asdict, replace

from .finance import Deal, analyze, what_if
from .listing import INSTRUCTIONS, SCHEMA, Listing, read_listing
from .rent import RentError, estimate_rent


def prompt() -> str:
    """The instructions and schema, for a model that the page calls itself."""
    return json.dumps({"instructions": INSTRUCTIONS, "schema": SCHEMA})


def read(text: str, answer: str) -> str:
    """Check a reader's raw answer against the listing it came from."""
    listing: Listing = read_listing(text, lambda *_: answer)
    return json.dumps({**asdict(listing), "monthly_hoa": listing.monthly_hoa})


def break_even_price(deal: Deal) -> float | None:
    """The price where cash flow is zero, or None if no price gets there.

    With everything else fixed, cash flow falls in a straight line as price rises.
    """
    here = analyze(deal).monthly_cash_flow
    slope = (analyze(replace(deal, price=deal.price * 2)).monthly_cash_flow - here) / deal.price
    price = deal.price - here / slope if slope else 0
    return price if price > 0 else None


def evaluate(inputs: str) -> str:
    """Run the deal. A missing rent is estimated from HUD's figures."""
    values = json.loads(inputs)
    if values["price"] is None:
        raise ValueError("This listing has no price. Add one to see a result.")
    if values["interest_rate"] is None or values["down_payment_pct"] is None:
        raise ValueError("Add an interest rate and a down payment to see a result.")
    rent, estimate = values["rent"], None
    if rent is None:
        try:
            estimate = estimate_rent(values["zip_code"], values["beds"], values["units"])
        except RentError as error:
            raise ValueError(f"{error} Or enter the rent yourself.") from error
        rent = estimate.middle

    deal = Deal(
        price=values["price"],
        monthly_rent=rent,
        interest_rate=values["interest_rate"],
        down_payment_pct=values["down_payment_pct"],
        monthly_hoa=values["monthly_hoa"] or 0.0,
    )
    result = {
        "rent": rent,
        "estimate": estimate and asdict(estimate),
        "deal": asdict(deal),
        "analysis": asdict(analyze(deal)),
        "break_even_price": break_even_price(deal),
        "what_if": [
            {"name": name, "cash_flow": case.monthly_cash_flow, "verdict": case.verdict}
            for name, case in what_if(deal).items()
        ],
    }
    if estimate:
        result["range"] = {
            end: analyze(replace(deal, monthly_rent=getattr(estimate, end))).verdict
            for end in ("low", "high")
        }
    return json.dumps(result)
