# Rental Deal Analyzer

Is this Salt Lake rental a good buy? The goal is an AI agent you can paste a listing into. It will estimate the rent, run the mortgage and cash flow math, and explain its answer.

**Status:** the math works and is tested. The agent isn't built yet.

## Try it

```bash
pip install -e ".[dev]"
analyze-deal examples/duplex.json
pytest
```

The example is a made-up duplex:

```
Cash invested               $156,800
Mortgage                   $2,655/mo
Property tax               $3,197/yr
Net operating income      $27,424/yr
Cash flow                   -$369/mo
Cap rate                        4.9%
Cash-on-cash return            -2.8%
Debt coverage                   0.86
Break-even rent            $4,092/mo

Verdict: SKIP
[no]  Cash flow is -$369 a month (want above $0)
[no]  Cash-on-cash return is -2.8% (want 6% or more)
[no]  Debt coverage is 0.86 (want 1.20 or more)
```

## How the math works

Only `price`, `monthly_rent` and `interest_rate` are required. Everything else has a default you can override in the JSON file. All the defaults are in [`finance.py`](src/deal_analyzer/finance.py).

- **Net operating income** is rent after vacancy, minus management, repairs, savings for big replacements, property tax, insurance and HOA.
- **Cash flow** is net operating income minus the mortgage.
- **Cash-on-cash return** is a year of cash flow divided by the cash you put in.
- **Debt coverage** is net operating income divided by the mortgage.
- **Verdict:** "good" means positive cash flow, at least 6% cash-on-cash and at least 1.20 debt coverage. "Borderline" means cash flow is positive but another check fails. Anything else is "skip". These cutoffs are rules of thumb.

Property tax follows Utah's rules: long-term rentals get the [45% primary residence exemption](https://tax.utah.gov/forms-pubs/pub-27). The default rate is Salt Lake County's [2024 median, 1.0381%](https://www.saltlakecounty.gov/globalassets/1-site-files/property-tax/tax-rates/averagetaxrates.pdf). Rates vary a lot by area, so use the property's own rate when you have it.

## Plan

| Step | What it adds | Done when |
|---|---|---|
| 1. Math | Tested cash flow calculations | Done |
| 2. Listing reader | Claude turns pasted listing text into structured fields | Fields match hand labels on 30 listings |
| 3. Rent estimate | A rent range from HUD rents by ZIP code and comparable listings | Error is measured against real asking rents |
| 4. Agent | Claude picks which tools to call, then explains the verdict | Every number in the answer comes from a tool |
| 5. Evals | A repeatable test set, scored on every change | Results are published here, misses included |
| 6. Demo | A web page anyone can try | It's linked from the portfolio |

### Design choices

- **The model never does the math.** It calls tested functions, so the numbers are repeatable.
- **You paste the listing in.** Listing sites restrict automated collection, so this project doesn't scrape them.
- **We test rent, not sale price.** Utah is a [nondisclosure state](https://www.deseret.com/2019/8/18/20802340/home-prices-nondisclosure-tom-brady-zillow-taxes), so sale prices aren't public. Asking rents can be checked.
- **Baselines come first.** The agent has to beat a plain HUD rent lookup to be worth using.

This is a learning project, not financial advice.
