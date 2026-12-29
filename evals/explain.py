"""Check how often the model's explanations survive the fact checks.

python evals/explain.py              the local model (needs Ollama running)
python evals/explain.py --save out.md

It prints every sentence next to its result, because the checks catch wrong
numbers and wrong direction but can't judge whether the writing is any good.
"""

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from deal_analyzer.explain import explain, gather_facts  # noqa: E402
from deal_analyzer.finance import Deal  # noqa: E402
from deal_analyzer.listing import Model  # noqa: E402
from deal_analyzer.models import ollama  # noqa: E402

# Made-up deals that cover each verdict and the odd cases.
DEALS = {
    "duplex, skip": Deal(560_000, 3_600, 0.065, annual_insurance=1_800),
    "townhome with HOA, skip": Deal(415_000, 2_100, 0.065, monthly_hoa=180),
    "rent below running costs, skip": Deal(300_000, 500, 0.065, monthly_hoa=400),
    "just short, skip": Deal(400_000, 2_810, 0.06),
    "thin margin, borderline": Deal(300_000, 2_600, 0.065),
    "almost good, borderline": Deal(350_000, 3_200, 0.065),
    "low down payment, borderline": Deal(250_000, 2_500, 0.07, down_payment_pct=0.1),
    "clear pass, good": Deal(300_000, 3_300, 0.06),
    "narrow pass, good": Deal(300_000, 2_900, 0.065),
    "paid in cash, good": Deal(300_000, 2_500, 0.05, down_payment_pct=1),
}


def evaluate(model: Model) -> str:
    lines, passed, total, failures = [], 0, 0, 0
    started = time.perf_counter()
    for name, deal in DEALS.items():
        result = explain(deal, model)
        print(f"{name}: {result.model_error or 'done'}", file=sys.stderr)
        lines += [f"## {name}", ""]
        if result.model_error:
            failures += 1
        for fact, point in zip(gather_facts(deal), (result.summary, *result.points)):
            total += 1
            passed += point.by_model
            note = "ok" if point.by_model else f"REPLACED ({point.problem or result.model_error})"
            lines += [f"- **{point.title}** [{note}]: {point.text}", f"  - Facts: {fact.facts}"]
        lines.append("")
    if failures == len(DEALS):
        raise SystemExit("The model failed on every deal, so there is no score to report.")
    seconds = (time.perf_counter() - started) / len(DEALS)
    return "\n".join([
        f"Sentences that passed every check: {passed}/{total} ({passed / total:.0%})",
        f"Deals the model couldn't explain at all: {failures}/{len(DEALS)}",
        f"Average time per deal: {seconds:.0f}s",
        "",
        *lines,
    ])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--save", type=Path, help="also write the result to this file")
    args = parser.parse_args()
    report = evaluate(ollama)
    print(report)
    if args.save:
        args.save.write_text(report + "\n")
