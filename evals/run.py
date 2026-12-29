"""Score a listing reader on evals/listings.json.

python evals/run.py              the local model
python evals/run.py --baseline   simple pattern matching, the score to beat
"""

import argparse
import json
import re
import sys
import time
from dataclasses import fields
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from deal_analyzer.listing import Listing, ListingError, Model, read_listing  # noqa: E402
from deal_analyzer.models import ollama  # noqa: E402

CASES = Path(__file__).parent / "listings.json"
PERIODS = {"month": "monthly", "mo": "monthly", "quarter": "quarterly", "year": "yearly"}


def baseline(instructions: str, listing: str, schema: dict) -> str:
    """Pattern matching with no AI: takes the first thing that looks right."""

    def first(pattern: str) -> str | None:
        match = re.search(pattern, listing, re.IGNORECASE)
        return match.group(1) if match else None

    def number(pattern: str) -> float | None:
        text = first(pattern)
        return float(text.replace(",", "")) if text else None

    hoa = re.search(r"HOA\D{0,8}\$([\d,]+)\s*(?:/|per )?\s*(mo|quarter|year)", listing, re.I)
    units = first(r"\b(duplex|triplex|fourplex)\b")
    return json.dumps({
        "address": first(r"(\d+ [A-Z][a-z]+ (?:St|Ln|Ct|Ave|Rd|Way|Cir|Dr|Blvd)\b)"),
        "zip_code": first(r"\b(84\d{3})\b"),
        "price": number(r"\$(\d{3},\d{3})"),
        "beds": number(r"(\d+)\s*(?:beds?|bd|bedrooms?)\b"),
        "baths": number(r"([\d.]+)\s*(?:baths?|ba|bathrooms?)\b"),
        "sqft": number(r"([\d,]+)\s*(?:sq ft|sqft|square feet)"),
        "units": {"duplex": 2, "triplex": 3, "fourplex": 4}.get((units or "").lower()),
        "year_built": number(r"built:? (?:in )?(\d{4})"),
        "hoa_amount": float(hoa[1].replace(",", "")) if hoa else (0 if first(r"(no hoa)") else None),
        "hoa_period": PERIODS[hoa[2].lower()] if hoa else None,
        "current_rent": number(r"\$([\d,]+)\s*(?:/|per )mo"),
    })


def grade(expected, actual) -> str:
    """'missed' is a blank. 'wrong' is worse: a value that shouldn't be there."""
    if isinstance(expected, str) and isinstance(actual, str):
        expected, actual = expected.lower().strip(), actual.lower().strip()
    if expected == actual:
        return "right"
    return "missed" if actual is None else "wrong"


def evaluate(model: Model) -> list[dict]:
    """A listing the model can't read counts as all blanks, not as skipped."""
    rows = []
    failures = 0
    cases = json.loads(CASES.read_text())
    unreadable = Listing(**dict.fromkeys(f.name for f in fields(Listing) if f.name != "rejected"))
    for case in cases:
        try:
            listing = read_listing(case["text"], model)
        except ListingError as error:
            print(f"{case['id']}: {error}", file=sys.stderr)
            listing = unreadable
            failures += 1
        for field, expected in case["expected"].items():
            actual = getattr(listing, field)
            result = grade(expected, actual)
            rows.append({"case": case["id"], "field": field, "expected": expected,
                         "actual": actual, "result": result})
    if failures == len(cases):
        raise SystemExit("Every listing failed, so there is no score to report.")
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description="Score a listing reader.")
    parser.add_argument("--baseline", action="store_true", help="score pattern matching instead")
    args = parser.parse_args()
    start = time.perf_counter()
    rows = evaluate(baseline if args.baseline else ollama)

    def count(result: str, items: list[dict]) -> int:
        return sum(row["result"] == result for row in items)

    print(f"{'field':<14}{'right':>7}{'missed':>8}{'wrong':>7}")
    for field in dict.fromkeys(row["field"] for row in rows):
        items = [row for row in rows if row["field"] == field]
        print(f"{field:<14}{count('right', items):>7}{count('missed', items):>8}"
              f"{count('wrong', items):>7}")
    bad_cases = {row["case"] for row in rows if row["result"] != "right"}
    cases = {row["case"] for row in rows}
    print(f"\nFields right: {count('right', rows)}/{len(rows)} "
          f"({count('right', rows) / len(rows):.1%}), wrong: {count('wrong', rows)}")
    print(f"Listings fully right: {len(cases) - len(bad_cases)}/{len(cases)}")
    print(f"Time: {time.perf_counter() - start:.1f}s\n")
    for row in rows:
        if row["result"] != "right":
            print(f"{row['result']:<7}{row['case']}: {row['field']} should be "
                  f"{row['expected']}, got {row['actual']}")


if __name__ == "__main__":
    main()
