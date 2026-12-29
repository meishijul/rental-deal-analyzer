"""Explain a verdict in plain English.

Python works out every fact. The model only puts them into words, one point at
a time, and each point is checked against its own facts. A point that uses any
other number, or says the opposite of the math, is replaced with a plain
sentence written by Python. So there is always an explanation, even with no
model running.
"""

import json
import re
from dataclasses import dataclass

from .finance import Analysis, Deal, analyze, dollars, price_for_good, rent_for_good, what_if
from .listing import ListingError, Model

VERDICTS = ("skip", "borderline", "good")  # worst to best
MAX_CHARACTERS = 400

INSTRUCTIONS = """You explain rental property math to someone buying their first rental.
You get a verdict and a few points. Each point has facts that are already worked out.
For each point, write one or two short sentences in plain, everyday English.
- Say what the numbers mean for the buyer. Don't just list them.
- Use only that point's own facts. Copy its numbers exactly as written, with $ and %.
- Never calculate, round, compare or estimate a new number, in digits or in words.
- Never add a reason, risk or tip that isn't in the facts.
- Agree with the facts: a loss is a loss, and a missed target is missed.
- A target is only a yardstick. Never say a result happened because of a target.
- Talk to the buyer as "you". No headings, no lists, no hype.
In "summary", write a full sentence with the verdict word and the main reason for it."""


@dataclass(frozen=True)
class Point:
    name: str
    title: str
    text: str
    passed: bool | None  # None when the point isn't one of the verdict's checks
    by_model: bool = False
    problem: str | None = None  # why the model's version was thrown out


@dataclass(frozen=True)
class Explanation:
    verdict: str
    summary: Point
    points: tuple[Point, ...]
    # Set when the model couldn't be used at all. Safe to show a person.
    model_error: str | None = None


@dataclass(frozen=True)
class Fact:
    """What one point may say. `plain` is Python's own wording of it."""

    name: str
    title: str
    facts: str
    plain: str
    must_mention: tuple[str, ...]
    good_news: bool | None = None
    passed: bool | None = None
    verdicts: tuple[str, ...] = VERDICTS  # verdict words this point may use


NUMBER = re.compile(r"(\$)?(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(%|percent\b|[a-z]+)?", re.IGNORECASE)
SCALES = {"k", "m", "b", "thousand", "million", "billion", "hundred"}
NUMBER_WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|\w+teen|twenty|thirty|forty|"
    r"fifty|sixty|seventy|eighty|ninety|hundreds?|thousands?|millions?|dozens?|half|halves|"
    r"thirds?|quarters?|twice|doubles?|doubled|triples?|tripled)\b",
    re.IGNORECASE,
)
LOSS = re.compile(r"\b(los[es]\w*|losing|negative|short\w*)\b|-\s*\$", re.IGNORECASE)
MISS = re.compile(
    r"\b(los[es]\w*|losing|negative|short\w*|below|under|less|lower|miss\w*|fail\w*|not|"
    r"only|cannot)\b|n['’]t\b|-\s*\$",
    re.IGNORECASE,
)
HIT = re.compile(
    r"\b(profit\w*|clears|exceeds|beats|meets|passes|comfortabl[ey]|healthy|strong|great)\b",
    re.IGNORECASE,
)


def numbers(text: str) -> set[tuple[str, float]]:
    """Numbers with their unit, so $6 and 6% are different."""
    found = set()
    for dollar, digits, after in NUMBER.findall(text):
        after = after.lower()
        unit = "%" if after in ("%", "percent") else after if after in SCALES else ""
        found.add((dollar + unit, float(digits.replace(",", ""))))
    return found


def find_problem(text: object, fact: Fact) -> str | None:
    """Why the model's sentence can't be used, or None if it passes every check."""
    if not isinstance(text, str) or not text.strip():
        return "blank"
    if len(text) > MAX_CHARACTERS:
        return "too long"
    if extra := numbers(text) - numbers(fact.facts):
        return "number not in the facts: " + ", ".join(f"{unit}{n:g}" for unit, n in sorted(extra))
    allowed = {word.lower() for word in NUMBER_WORDS.findall(fact.facts)}
    if extra := {word.lower() for word in NUMBER_WORDS.findall(text)} - allowed:
        return "number not in the facts: " + ", ".join(sorted(extra))
    if missing := [key for key in fact.must_mention if not numbers(key) <= numbers(text)]:
        return "left out " + ", ".join(missing)
    if fact.good_news is True and LOSS.search(text):
        return "sounds negative, but the math is positive"
    if fact.good_news is False and (not MISS.search(text) or HIT.search(text)):
        return "sounds positive, but the math is negative"
    used = {word for word in VERDICTS if re.search(rf"\b{word}\b", text, re.IGNORECASE)}
    if used - set(fact.verdicts):
        return "names the wrong verdict"
    if fact.name == "summary" and fact.verdicts[0] not in used:
        return "leaves out the verdict"
    return None


def amount(cash_flow: float) -> int:
    """A gain or loss in whole dollars, never $0, so it can't read as neither."""
    return max(1, round(abs(cash_flow)))


def near(value: float, target: float, style: str) -> str:
    """Format a number, adding digits if rounding would make a miss look like a hit."""
    digits = {"%": 1, "f": 2}[style]
    while value < target <= float(f"{value:.{digits + 2 if style == '%' else digits}f}"):
        digits += 1
    return f"{value:.{digits}{style}}"


def tidy(text: str) -> str:
    """One line, starting with a capital letter."""
    text = " ".join(text.split())
    return text[0].upper() + text[1:]


def cash_flow_fact(deal: Deal, result: Analysis) -> Fact:
    passed = result.monthly_cash_flow > 0
    rent, mortgage = round(deal.monthly_rent), round(result.monthly_mortgage)
    flow = amount(result.monthly_cash_flow)
    # Worked out from the rounded figures so the sentence adds up.
    costs = rent - mortgage - (flow if passed else -flow)
    included = "empty months, management, repairs, property tax" + (
        ", insurance and HOA fees" if deal.monthly_hoa else " and insurance"
    )
    left = f"{dollars(flow)} a month left over" if passed else f"{dollars(flow)} a month short"
    loan = f" The mortgage takes {dollars(mortgage)}." if mortgage else ""
    ending = (
        f"That leaves you about {dollars(flow)} a month."
        if passed
        else f"You'd be about {dollars(flow)} short every month."
    )
    return Fact(
        name="cash_flow",
        title="Monthly cash flow",
        facts=f"Rent coming in: {dollars(rent)} a month. Running costs ({included}): "
        f"{dollars(costs)} a month. "
        + (f"Mortgage: {dollars(mortgage)} a month. " if mortgage else "There is no mortgage. ")
        + f"Result: {left}.",
        plain=f"Rent brings in {dollars(rent)} a month. Running costs ({included}) take "
        f"{dollars(costs)}.{loan} {ending}",
        must_mention=(dollars(flow),),
        good_news=passed,
        passed=passed,
    )


def return_fact(result: Analysis) -> Fact:
    passed = result.cash_on_cash >= 0.06
    rate = near(result.cash_on_cash, 0.06, "%").removeprefix("-")
    cash = dollars(result.cash_invested)
    if result.cash_on_cash < 0:
        outcome = f"you lose {rate} of that cash every year"
        plain = f"You'd put in {cash} of cash and lose {rate} of it a year. The target is a 6% gain."
    else:
        outcome = f"you earn {rate} on that cash every year"
        plain = f"You'd put in {cash} of cash and earn {rate} on it a year. " + (
            "That meets the 6% target." if passed else "That's below the 6% target."
        )
    return Fact(
        name="return",
        title="Return on your cash",
        facts=f"Cash you put in: {cash}. Result: {outcome}. Target: 6% or more. "
        f"The target is {'met' if passed else 'missed'}.",
        plain=plain,
        must_mention=(rate,),
        good_news=passed,
        passed=passed,
    )


def coverage_fact(result: Analysis) -> Fact:
    passed = result.debt_coverage >= 1.2
    name, title = "debt_coverage", "Room to cover the mortgage"
    if result.net_operating_income <= 0:
        return Fact(
            name=name,
            title=title,
            facts="Rent doesn't cover the running costs, so nothing is left for the mortgage.",
            plain="Rent doesn't cover the running costs, so nothing is left for the mortgage.",
            must_mention=(),
            good_news=False,
            passed=False,
        )
    earned = near(result.debt_coverage, 1.2, "f")
    return Fact(
        name=name,
        title=title,
        facts=f"After running costs, the property earns ${earned} for every $1 of mortgage. "
        f"Target: $1.20 or more. The target is {'met' if passed else 'missed'}.",
        plain=f"After running costs, the property earns ${earned} for every $1 of mortgage. "
        f"That's {'enough to meet' if passed else 'below'} the $1.20 target.",
        must_mention=(f"${earned}",),
        good_news=passed,
        passed=passed,
    )


def risk_fact(deal: Deal, result: Analysis) -> Fact:
    """The what-if that hurts most: worst verdict first, then lowest cash flow."""
    name, case = min(
        what_if(deal).items(),
        key=lambda item: (VERDICTS.index(item[1].verdict), item[1].monthly_cash_flow),
    )
    event = {
        "Rent is 10% lower": "rent came in 10% lower",
        "Rate is 1 point higher": "the mortgage rate were 1 point higher",
        "Vacancy doubles": "the home sat empty for double the time",
        "Repairs double": "repairs cost double",
    }[name]
    flow = amount(case.monthly_cash_flow)
    ahead = case.monthly_cash_flow > 0
    outcome = f"{dollars(flow)} a month {'left over' if ahead else 'short'}"
    same = case.verdict == result.verdict
    change = f"still be {case.verdict}" if same else f"be {case.verdict} instead of {result.verdict}"
    return Fact(
        name="risk",
        title="What could go wrong",
        facts=f"The most damaging change tested: if {event}. Result: {outcome}. "
        f"The verdict would {change}.",
        plain=f"The most damaging change tested: if {event}, you'd "
        f"{'have' if ahead else 'be'} {outcome}. The verdict would {change}.",
        must_mention=(dollars(flow),),
        good_news=ahead,
        verdicts=(case.verdict, result.verdict),
    )


def room_fact(deal: Deal, result: Analysis) -> Fact:
    """For a good deal, how far rent can fall. Otherwise, what would make it good."""
    if result.verdict == "good":
        rent, floor = dollars(deal.monthly_rent), dollars(result.break_even_rent)
        return Fact(
            name="room",
            title="How much room you have",
            facts=f"Expected rent: {rent} a month. Rent where you'd break even: {floor} a month.",
            plain=f"You're counting on {rent} a month in rent. You'd break even at about {floor}.",
            must_mention=(floor,),
        )
    rent, price = rent_for_good(deal), price_for_good(deal)
    options, keys = [], []
    if rent is not None:
        options.append(f"rent of about {dollars(rent)} a month at the same price")
        keys.append(dollars(rent))
    if price is not None:
        options.append(f"a price of about {dollars(price)} at the same rent")
        keys.append(dollars(price))
    needs = ", or ".join(options)
    return Fact(
        name="room",
        title="What would make it good",
        facts=f"Now: rent {dollars(deal.monthly_rent)} a month, price {dollars(deal.price)}. "
        + (f"To be a good deal it needs {needs}." if needs else
           "No change to rent or price alone makes this a good deal."),
        plain=f"To be a good deal it needs {needs}." if needs else
        "Changing the rent or the price alone wouldn't make this a good deal.",
        must_mention=tuple(keys),
    )


def summary_fact(result: Analysis, checks: list[Fact]) -> Fact:
    flow = dollars(amount(result.monthly_cash_flow))
    missed = [check.title.lower() for check in checks if not check.passed]
    if result.verdict == "good":
        reason = f"it leaves you about {flow} a month and passes every check"
    elif result.verdict == "borderline":
        reason = f"it leaves you about {flow} a month, but misses the target for {' and '.join(missed)}"
    else:
        reason = f"the rent doesn't cover all the costs, so you'd be about {flow} short every month"
    label = {"good": "a good deal", "borderline": "borderline", "skip": "a skip"}[result.verdict]
    return Fact(
        name="summary",
        title="Verdict",
        facts=f"Verdict: {result.verdict}. Main reason: {reason}.",
        plain=f"This one is {label}: {reason}.",
        must_mention=(flow,),
        # Borderline is mixed news, so neither tone is wrong.
        good_news={"good": True, "borderline": None, "skip": False}[result.verdict],
        verdicts=(result.verdict,),
    )


def gather_facts(deal: Deal) -> list[Fact]:
    """The summary first, then every point, in the order a person should read them."""
    result = analyze(deal)
    checks = [cash_flow_fact(deal, result), return_fact(result)]
    if result.debt_coverage is not None:
        checks.append(coverage_fact(result))
    return [summary_fact(result, checks), *checks, risk_fact(deal, result), room_fact(deal, result)]


def explain(deal: Deal, model: Model | None = None) -> Explanation:
    """Explain the deal's verdict. With no model, Python's own wording is used."""
    facts = gather_facts(deal)
    answer: dict = {}
    error = None
    if model is not None:
        names = [fact.name for fact in facts]
        schema = {
            "type": "object",
            "properties": {name: {"type": "string"} for name in names},
            "required": names,
        }
        request = "\n".join(f"{fact.name}: {fact.facts}" for fact in facts)
        try:
            answer = json.loads(model(INSTRUCTIONS, request, schema))
            if not isinstance(answer, dict):
                answer, error = {}, "The model's reply wasn't a set of points."
        except json.JSONDecodeError:
            error = "The model didn't reply with valid JSON."
        except ListingError as problem:
            error = str(problem)

    points = []
    for fact in facts:
        text = answer.get(fact.name)
        problem = find_problem(text, fact) if model is not None and error is None else None
        by_model = model is not None and error is None and problem is None
        points.append(Point(
            name=fact.name,
            title=fact.title,
            text=tidy(text) if by_model else fact.plain,
            passed=fact.passed,
            by_model=by_model,
            problem=problem,
        ))
    return Explanation(analyze(deal).verdict, points[0], tuple(points[1:]), error)
