import json
from pathlib import Path

ROOT = Path(__file__).parent.parent


def test_saved_answers_match_the_published_score():
    """The page may only show the model's one known mistake, and has to admit it."""
    cases = {c["id"]: c for c in json.loads((ROOT / "evals" / "listings.json").read_text())}
    for sample in json.loads((ROOT / "web" / "samples.json").read_text())["samples"]:
        expected = cases[sample["id"]]["expected"]
        wrong = {name for name in expected if sample["answer"][name] != expected[name]}
        assert wrong == ({"address"} if sample["id"] == "hoa-mentioned-no-fee" else set())
        assert bool(wrong) == ("note" in sample)
