import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_saved_answers_match_the_published_score():
    """The model got every field right on these 20 listings, so the page must show that."""
    cases = {c["id"]: c for c in json.loads((ROOT / "evals" / "listings.json").read_text())}
    for sample in json.loads((ROOT / "web" / "samples.json").read_text())["samples"]:
        assert sample["answer"] == cases[sample["id"]]["expected"]
