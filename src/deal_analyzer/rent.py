"""Estimate rent from HUD's 2027 Small Area Fair Market Rents.

HUD sets these near the 40th percentile of what recent movers pay in each ZIP
code, with basic utilities included. They're a cautious starting point, not an
appraisal: they know nothing about a home's size, condition or parking.
"""

import csv
from dataclasses import dataclass
from functools import cache
from importlib.resources import files

DATA = "data/hud_rents_salt_lake_fy2027.csv"
# HUD's own rule for homes with more than four bedrooms.
EXTRA_BEDROOM = 0.15
# Housing agencies can normally pay 90% to 110% of HUD's figure. We borrow that
# as a planning range. It is not a statistical margin of error.
LOW, HIGH = 0.90, 1.10


class RentError(ValueError):
    """There isn't enough information to estimate rent."""


@dataclass(frozen=True)
class RentEstimate:
    low: float
    middle: float
    high: float
    notes: tuple[str, ...]


@cache
def hud_rents() -> dict[str, tuple[int, ...]]:
    """ZIP code to monthly rent for 0, 1, 2, 3 and 4 bedrooms."""
    text = files(__package__).joinpath(DATA).read_text()
    rows = list(csv.reader(text.splitlines()))[1:]
    return {row[0]: tuple(int(value) for value in row[1:]) for row in rows}


def unit_rent(zip_code: str, beds: int) -> float:
    rents = hud_rents()[zip_code]
    if beds < len(rents):
        return rents[beds]
    return rents[4] * (1 + EXTRA_BEDROOM * (beds - 4))


def estimate_rent(zip_code: str | None, beds: float | None, units: float | None = None) -> RentEstimate:
    """Monthly rent for the whole property. `beds` is the total across units."""
    if zip_code is None or beds is None:
        raise RentError("A rent estimate needs a ZIP code and a bedroom count.")
    zip_code = zip_code[:5]
    if zip_code not in hud_rents():
        raise RentError(f"There's no HUD rent for {zip_code}. This covers the Salt Lake City area.")
    count = 1 if units is None else units
    if beds < 0 or beds != int(beds) or count < 1 or count != int(count):
        raise RentError("Bedrooms and units have to be whole numbers.")
    if beds % count:
        raise RentError(f"{beds:g} bedrooms don't split evenly across {count:g} units.")

    per_unit = int(beds // count)
    middle = unit_rent(zip_code, per_unit) * count
    size = "studio" if per_unit == 0 else f"{per_unit}-bedroom"
    notes = [f"HUD 2027 rent for a {size} home in {zip_code}, with basic utilities included."]
    if count > 1:
        notes.append(f"Assumes {count:g} units with {per_unit} bedrooms each.")
    return RentEstimate(middle * LOW, middle, middle * HIGH, tuple(notes))
