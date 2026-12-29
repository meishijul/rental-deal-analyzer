"""Run an analysis on a deal saved as JSON: analyze-deal examples/duplex.json"""

import argparse
import json
from pathlib import Path

from .finance import Analysis, Deal, analyze, dollars


def report(result: Analysis) -> str:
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
    return "\n".join([*lines, "", f"Verdict: {result.verdict.upper()}", *result.reasons])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Analyze a rental deal.")
    parser.add_argument("file", type=Path, help="JSON file with the deal's inputs")
    args = parser.parse_args(argv)
    try:
        deal = Deal(**json.loads(args.file.read_text()))
    except (OSError, TypeError, ValueError) as error:
        parser.error(str(error))
    print(report(analyze(deal)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
