"""Score a listing reader on evals/listings.json.

python evals/run.py              the local model
python evals/run.py --baseline   simple pattern matching, the score to beat
python evals/run.py --cases evals/holdout.json   listings never used to tune the reader

To split a slow run across machines, run each part and then combine them:
python evals/run.py --part 1/5 --save part1.json
python evals/run.py --combine part*.json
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


def evaluate(
    model: Model, part: int = 1, parts: int = 1, cases: Path = CASES
) -> list[dict]:
    """A listing the model can't read counts as all blanks, not as skipped."""
    rows = []
    unreadable = Listing(**dict.fromkeys(f.name for f in fields(Listing) if f.name != "rejected"))
    for case in json.loads(cases.read_text())[part - 1 :: parts]:
        start = time.perf_counter()
        error = None
        try:
            listing = read_listing(case["text"], model)
        except ListingError as problem:
            listing, error = unreadable, str(problem)
        seconds = time.perf_counter() - start
        print(f"{case['id']}: {error or 'read'} ({seconds:.0f}s)", file=sys.stderr)
        for field, expected in case["expected"].items():
            actual = getattr(listing, field)
            rows.append({"case": case["id"], "field": field, "expected": expected,
                         "actual": actual, "result": grade(expected, actual),
                         "error": error, "seconds": seconds})
    return rows


def summary(rows: list[dict]) -> str:
    cases = {row["case"]: row for row in rows}
    failed = [name for name, row in cases.items() if row["error"]]
    if len(failed) == len(cases):
        raise SystemExit("Every listing failed, so there is no score to report.")

    def count(result: str, items: list[dict]) -> int:
        return sum(row["result"] == result for row in items)

    lines = [f"{'field':<14}{'right':>7}{'missed':>8}{'wrong':>7}"]
    for field in dict.fromkeys(row["field"] for row in rows):
        items = [row for row in rows if row["field"] == field]
        lines.append(f"{field:<14}{count('right', items):>7}{count('missed', items):>8}"
                     f"{count('wrong', items):>7}")
    bad = [row for row in rows if row["result"] != "right"]
    perfect = len(cases) - len({row["case"] for row in bad} | set(failed))
    lines += [
        "",
        f"Fields right: {count('right', rows)}/{len(rows)} "
        f"({count('right', rows) / len(rows):.1%}), wrong: {count('wrong', rows)}",
        f"Listings fully right: {perfect}/{len(cases)}",
        f"Listings that couldn't be read: {len(failed)}",
        f"Average time per listing: {sum(r['seconds'] for r in cases.values()) / len(cases):.1f}s",
        "",
    ]
    lines += [f"{row['result']:<7}{row['case']}: {row['field']} should be "
              f"{row['expected']}, got {row['actual']}" for row in bad]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Score a listing reader.")
    parser.add_argument("--baseline", action="store_true", help="score pattern matching instead")
    parser.add_argument("--cases", type=Path, default=CASES, help="which listings to score")
    parser.add_argument("--part", default="1/1", help="which share of the listings to run")
    parser.add_argument("--save", type=Path, help="save raw results instead of a summary")
    parser.add_argument("--combine", type=Path, nargs="+", help="summarize saved results")
    args = parser.parse_args()
    if args.combine:
        rows = [row for path in args.combine for row in json.loads(path.read_text())]
        total = len(json.loads(args.cases.read_text()))
        if len({row["case"] for row in rows}) != total:
            raise SystemExit(f"Some of the {total} listings are missing, so there is no score.")
    else:
        part, parts = map(int, args.part.split("/"))
        rows = evaluate(baseline if args.baseline else ollama, part, parts, args.cases)
    if args.save:
        args.save.write_text(json.dumps(rows))
    else:
        print(summary(rows))


if __name__ == "__main__":
    main()
