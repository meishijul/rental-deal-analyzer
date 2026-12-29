"""Command line tools.

analyze-deal examples/duplex.json --explain
read-listing examples/listing.txt --rate 0.065
"""

import argparse
import json
import textwrap
from dataclasses import replace
from pathlib import Path

from .explain import Explanation, explain
from .finance import Deal, analyze, dollars, what_if
from .listing import Listing, ListingError, Model, read_listing
from .models import ollama
from .rent import estimate_rent


def report(deal: Deal) -> str:
    result = analyze(deal)
    coverage = "no loan" if result.debt_coverage is None else f"{result.debt_coverage:.2f}"
    rows = [
        ("Cash invested", f"{dollars(result.cash_invested)}"),
        ("Mortgage", f"{dollars(result.monthly_mortgage)}/mo"),
        ("Property tax", f"{dollars(result.annual_property_tax)}/yr"),
        ("Net operating income", f"{dollars(result.net_operating_income)}/yr"),
        ("Cash flow", f"{dollars(result.monthly_cash_flow)}/mo"),
        ("Cap rate", f"{result.cap_rate:.1%}"),
        ("Cash-on-cash return", f"{result.cash_on_cash:.1%}"),
        ("Debt coverage", coverage),
        ("Break-even rent", f"{dollars(result.break_even_rent)}/mo"),
    ]
    lines = [f"{label:<22}{value:>14}" for label, value in rows]
    lines += ["", f"Verdict: {result.verdict.upper()}", *result.reasons, "", "What if:"]
    for name, case in what_if(deal).items():
        lines.append(f"{name:<24}{dollars(case.monthly_cash_flow):>9}/mo  {case.verdict}")
    if deal.down_payment_pct < 0.2:
        lines += ["", "Under 20% down usually adds mortgage insurance, which isn't included."]
    return "\n".join(lines)


def describe_verdict(result: Explanation) -> str:
    """The explanation as text, marking every sentence the model didn't write."""
    lines = ["In plain English:"]
    for point in (result.summary, *result.points):
        mark = "" if point.by_model else " *"
        lines += ["", f"{point.title}{mark}", textwrap.fill(point.text, 80)]
    if result.model_error:
        lines += ["", f"* Written by Python, because the model couldn't be used. {result.model_error}"]
    elif any(not point.by_model for point in (result.summary, *result.points)):
        lines += ["", "* Written by Python, because the model's version failed a check."]
    return "\n".join(lines)


def main(argv: list[str] | None = None, model: Model = ollama) -> int:
    parser = argparse.ArgumentParser(description="Analyze a rental deal.")
    parser.add_argument("file", type=Path, help="JSON file with the deal's inputs")
    parser.add_argument("--explain", action="store_true", help="explain the verdict in plain English")
    args = parser.parse_args(argv)
    try:
        deal = Deal(**json.loads(args.file.read_text()))
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(report(deal))
    if args.explain:
        print("\n" + describe_verdict(explain(deal, model)))
    return 0


def describe(listing: Listing) -> str:
    rows = [(name, value) for name, value in vars(listing).items() if name != "rejected"]
    lines = [f"{name:<22}{'not stated' if value is None else value}" for name, value in rows]
    if listing.rejected:
        lines.append(f"\nIgnored, not found in the listing: {', '.join(listing.rejected)}")
    return "\n".join(lines)


def choose_rent(listing: Listing, expected: float | None) -> tuple[float, ...]:
    """Your number first, then rent being collected now, then HUD's low, middle and high."""
    if expected is not None:
        print(f"\nRent: {dollars(expected)}, the number you gave.")
        return (expected,)
    if listing.current_rent is not None:
        print(f"\nRent: {dollars(listing.current_rent)}, collected now according to the listing.")
        return (listing.current_rent,)
    guess = estimate_rent(listing.zip_code, listing.beds, listing.units)
    print(f"\nRent: about {dollars(guess.middle)} ({dollars(guess.low)} to {dollars(guess.high)})")
    print("\n".join(guess.notes))
    return (guess.low, guess.middle, guess.high)


def read_main(argv: list[str] | None = None, model: Model = ollama) -> int:
    parser = argparse.ArgumentParser(description="Read a pasted listing with a local model.")
    parser.add_argument("file", type=Path, help="text file with the listing pasted in")
    parser.add_argument("--rent", type=float, help="monthly rent you expect, instead of an estimate")
    parser.add_argument("--rate", type=float, help="mortgage rate as a decimal, such as 0.065")
    parser.add_argument("--explain", action="store_true", help="explain the verdict in plain English")
    args = parser.parse_args(argv)
    if args.rent is not None and args.rate is None:
        parser.error("add --rate to analyze the deal")
    if args.explain and args.rate is None:
        parser.error("add --rate to explain the verdict")
    try:
        listing = read_listing(args.file.read_text(), model)
        print(describe(listing))
        if args.rate is None:
            return 0
        if listing.price is None:
            parser.error("the listing has no price, so there is nothing to analyze")
        if listing.monthly_hoa is None:
            print("\nHOA fee is unknown, so this assumes there isn't one.")
        rents = choose_rent(listing, args.rent)
        middle = rents[len(rents) // 2]
        deal = Deal(
            price=listing.price,
            monthly_rent=middle,
            interest_rate=args.rate,
            monthly_hoa=listing.monthly_hoa or 0.0,
        )
        print("\n" + report(deal))
        for label, rent in zip(("low", "high"), (rents[0], rents[-1])):
            if rent != middle:
                verdict = analyze(replace(deal, monthly_rent=rent)).verdict
                print(f"At the {label} rent of {dollars(rent)}: {verdict}")
        if args.explain:
            print("\n" + describe_verdict(explain(deal, model)))
    except (OSError, ValueError, ListingError) as error:
        parser.error(str(error))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
