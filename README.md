# Rental Deal Analyzer

Is this Salt Lake rental a good buy? The goal is an AI agent you can paste a listing into. It will estimate the rent, run the mortgage and cash flow math, and explain its answer.

**Status:** the math is tested. The listing reader got 109 of 110 fields right on made-up listings it was never tuned on. It hasn't been tested on real ones yet. Rent estimates use HUD data. The model can explain a verdict, but it doesn't choose its own steps yet.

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

What if:
Rent is 10% lower           -$640/mo  skip
Rate is 1 point higher      -$651/mo  skip
Vacancy doubles             -$512/mo  skip
Repairs double              -$643/mo  skip
```

## Read a listing

This uses a free open model that runs on your own computer, so there's no API key or bill. Install [Ollama](https://ollama.com), then:

```bash
ollama pull gemma4:e4b     # about 6.6 GB
read-listing examples/listing.txt --rate 0.065
```

It estimates the rent for you, or you can add `--rent 2600` to use your own number.

To try another model, set `DEAL_MODEL` to its Ollama name. To use a hosted one, add a function to [`models.py`](src/deal_analyzer/models.py).

## Explain the verdict

```bash
analyze-deal examples/duplex.json --explain
```

The local model says in plain English why a deal is good, borderline or a skip, what could go wrong, and what rent or price would make it good. Python works out every fact first, including those, and the model only writes the sentences. It never sees the listing.

Each sentence is then checked against its own facts. It's replaced with one written by Python, and marked, if it:

- uses a number that isn't in those facts, in digits or in words
- leaves out the main number
- calls a loss a gain, or a gain a loss
- names the wrong verdict

With no model running, Python writes the whole explanation.

On 10 made-up deals, 58 of gemma4:e4b's 59 sentences passed. The other one added up the costs itself and got $3,061 instead of $2,994, so it was replaced. The checks can't catch everything: a sentence could give a wrong reason without using a wrong number, so read them yourself:

```bash
python evals/explain.py          # needs Ollama running
```

## Web page

```bash
python scripts/build_site.py --serve     # then open http://localhost:8000
```

The page has no server and no API key. The same tested Python runs in the visitor's browser through [Pyodide](https://pyodide.org), so there's no second copy of the math. It has up to four ways to read a listing, and says which one was used:

| Reader | AI? | Works when |
|---|---|---|
| Saved answer | Yes, but not live | You use one of the built-in samples |
| Ollama | Yes | You run the page on your own computer with Ollama |
| Chrome's [built-in model](https://developer.chrome.com/docs/ai/prompt-api) | Yes, accuracy not tested yet | Desktop Chrome 148 or later, with enough memory and disk space |
| Pattern matching | No | Always |

Every reader's answer goes through the same check, so numbers that aren't in the listing are thrown out.

## How accurate is it?

All the test listings are made up, with hand-written answers. Most have a trap: an old price, a lot size, projected rent, a quarterly HOA fee, or text that tries to give the model orders.

| Reader | Listings | Fields right | Wrong values | Listings fully right |
|---|---|---|---|---|
| Pattern matching, no AI | 10 held out | 102 of 110 (92.7%) | 4 | 4 of 10 |
| Local model (gemma4:e4b) | 10 held out | 109 of 110 (99.1%) | 1 | 9 of 10 |
| Pattern matching, no AI | 20 used for tuning | 208 of 220 (94.5%) | 8 | 9 of 20 |
| Local model (gemma4:e4b) | 20 used for tuning | 220 of 220 (100%) | 0 | 20 of 20 |

**The held-out rows are the fair test.** I fixed the reader's instructions after seeing its mistakes on the [first 20 listings](evals/listings.json), so a perfect score there proves little. Then I wrote [10 new ones](evals/holdout.json) and scored them once. The one mistake was harmless: it called an ordinary house 1 unit instead of leaving that blank.

How the first 20 went over time, before that fix:

- With long reasoning on: [219 of 220](https://github.com/meishijul/rental-deal-analyzer/actions/runs/52614415938), at almost 2 minutes per listing.
- With it off: [218 of 220](https://github.com/meishijul/rental-deal-analyzer/actions/runs/52625157307), at under 20 seconds per listing. One of the two mistakes mattered, because it read projected rent as real rent.

Most fields are easy, so the last column matters most. A wrong value is worse than a blank, because it can change the verdict without anyone noticing.

```bash
python evals/run.py --baseline
python evals/run.py              # needs Ollama running
python evals/run.py --cases evals/holdout.json
```

Next, this needs real listings. Made-up ones are cleaner than what people post.

## Where the rent comes from

It uses the first of these it has: your own number, the rent the listing says is being collected now, or HUD's 2027 [Small Area Fair Market Rent](https://www.huduser.gov/portal/datasets/fmr/smallarea/index.html) for the ZIP code and bedroom count.

HUD's figure is a rough guide:

- It sits near the [40th percentile](https://www.ecfr.gov/current/title-24/subtitle-B/chapter-VIII/part-888/subpart-A/section-888.113), so a nice home can rent for more.
- It includes basic utilities. If tenants pay their own, you'd collect less.
- It ignores size, condition and parking.
- The low and high figures are 90% and 110% of it. That's a planning range, not a measured margin of error.

## How the math works

Only `price`, `monthly_rent` and `interest_rate` are required. Everything else has a default you can override in the JSON file. All the defaults are in [`finance.py`](src/deal_analyzer/finance.py).

- **Net operating income** is rent after vacancy, minus management, repairs, savings for big replacements, property tax, insurance and HOA.
- **Cash flow** is net operating income minus the mortgage.
- **Cash-on-cash return** is a year of cash flow divided by the cash you put in.
- **Debt coverage** is net operating income divided by the mortgage.
- **Verdict:** "good" means positive cash flow, at least 6% cash-on-cash and at least 1.20 debt coverage. "Borderline" means cash flow is positive but another check fails. Anything else is "skip". These cutoffs are rules of thumb.

The report also reruns the deal with lower rent, a higher rate, more vacancy and bigger repair bills, one at a time.

Mortgage insurance isn't included. It usually applies when you put less than 20% down.

Property tax follows Utah's rules: long-term rentals get the [45% primary residence exemption](https://tax.utah.gov/forms-pubs/pub-27). The default rate is Salt Lake County's [2024 median, 1.0381%](https://www.saltlakecounty.gov/globalassets/1-site-files/property-tax/tax-rates/averagetaxrates.pdf). Rates vary a lot by area, so use the property's own rate when you have it.

## Plan

| Step | What it adds | Done when |
|---|---|---|
| 1. Math | Tested cash flow calculations | Done |
| 2. Listing reader | A local model turns pasted listing text into structured fields | It beats pattern matching on 20 made-up listings, then on real ones |
| 3. Rent estimate | A rent range from HUD rents by ZIP code (done), then comparable listings | Error is measured against real asking rents |
| 4. Agent | The model explains the verdict (done), then picks which tools to call | Every number in the answer comes from a tool |
| 5. Evals | A repeatable test set, scored on every change | Results are published here, misses included |
| 6. Demo | A web page anyone can try | It's linked from the portfolio |

### Design choices

- **The model never does the math.** It calls tested functions, so the numbers are repeatable.
- **Made-up numbers get thrown out.** Any number the model returns has to appear in the listing text, or it's dropped and reported.
- **It's free to run.** The model is local and easy to swap, so models can be compared on the same test set.
- **You paste the listing in.** Listing sites restrict automated collection, so this project doesn't scrape them.
- **We test rent, not sale price.** Utah is a [nondisclosure state](https://www.deseret.com/2019/8/18/20802340/home-prices-nondisclosure-tom-brady-zillow-taxes), so sale prices aren't public. Asking rents can be checked.
- **Baselines come first.** The agent has to beat a plain HUD rent lookup to be worth using.

This is a learning project, not financial advice.
