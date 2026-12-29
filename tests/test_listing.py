import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from deal_analyzer import models
from deal_analyzer.cli import read_main
from deal_analyzer.listing import ListingError, numbers_in, read_listing

TEXT = (Path(__file__).parent.parent / "examples" / "listing.txt").read_text()
ANSWER = {
    "address": "123 Example Ave", "zip_code": "84106", "price": 415000, "beds": 3, "baths": 2,
    "sqft": 1480, "units": None, "year_built": 1998, "hoa_amount": 540,
    "hoa_period": "quarterly", "current_rent": None,
}


def fake(**changes):
    """A stand-in model that gives a fixed answer."""
    return lambda instructions, listing, schema: json.dumps(ANSWER | changes)


def test_reads_fields_and_converts_hoa():
    listing = read_listing(TEXT, fake())
    assert (listing.price, listing.beds, listing.zip_code) == (415_000, 3, "84106")
    assert listing.monthly_hoa == pytest.approx(180)
    assert listing.rejected == ()


def test_made_up_values_are_rejected():
    listing = read_listing(TEXT, fake(current_rent=2_450, address="9 Fake St", beds="3"))
    assert listing.current_rent is None and listing.address is None and listing.beds is None
    assert set(listing.rejected) == {"current_rent", "address", "beds"}


def test_a_city_is_not_an_address():
    listing = read_listing(TEXT, fake(address="Salt Lake City"))
    assert listing.address is None and listing.rejected == ("address",)


def test_unknown_hoa_is_not_zero():
    assert read_listing(TEXT, fake(hoa_amount=None, hoa_period=None)).monthly_hoa is None
    no_fee = read_listing("Condo, no HOA", fake(hoa_amount=0, hoa_period=None))
    assert no_fee.monthly_hoa == 0


@pytest.mark.parametrize(
    ("text", "number"),
    [("$560K", 560_000), ("$1.2M", 1_200_000), ("$415,000.", 415_000), ("2.5 baths", 2.5),
     ("three bedrooms", 3), ("a duplex", 2), ("5 miles", 5)],
)
def test_numbers_in(text, number):
    assert number in numbers_in(text)


@pytest.mark.parametrize("text", ["No HOA!", "HOA: none", "HOA fee: $0", "without an HOA"])
def test_no_hoa_phrases(text):
    assert read_listing(text, fake(hoa_amount=0, hoa_period=None)).monthly_hoa == 0


def test_zero_hoa_needs_support_in_the_text():
    listing = read_listing("HOA: $0.50 per sq ft", fake(hoa_amount=0, hoa_period=None))
    assert listing.monthly_hoa is None and "hoa_amount" in listing.rejected


@pytest.mark.parametrize("reply", ["not json", "[]"])
def test_bad_replies(reply):
    with pytest.raises(ListingError):
        read_listing(TEXT, lambda *_: reply)


def test_cli_goes_from_listing_to_verdict(tmp_path, capsys):
    file = tmp_path / "listing.txt"
    file.write_text(TEXT)
    assert read_main([str(file), "--rent", "2600", "--rate", "0.065"], model=fake()) == 0
    assert "Verdict: SKIP" in capsys.readouterr().out


@pytest.fixture
def server(monkeypatch):
    """A tiny stand-in for Ollama."""
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"] = self.path
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            self.send_response(seen.get("status", 200))
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": json.dumps(ANSWER)}}).encode())

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("OLLAMA_URL", f"http://127.0.0.1:{httpd.server_port}")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    yield seen
    httpd.shutdown()
    httpd.server_close()


def test_ollama_request(server, monkeypatch):
    monkeypatch.setenv("DEAL_MODEL", "some-model")
    assert read_listing(TEXT, models.ollama).price == 415_000
    assert server["path"] == "/api/chat"
    assert server["body"]["model"] == "some-model"
    assert server["body"]["format"]["type"] == "object"
    assert server["body"]["stream"] is False
    assert server["body"]["think"] is False


def test_missing_model_says_how_to_install_it(server):
    server["status"] = 404
    with pytest.raises(ListingError, match="ollama pull"):
        read_listing(TEXT, models.ollama)


def test_ollama_not_running(monkeypatch):
    monkeypatch.setenv("OLLAMA_URL", "http://127.0.0.1:1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    with pytest.raises(ListingError, match="Is it running"):
        read_listing(TEXT, models.ollama)


@pytest.mark.parametrize(
    ("changes", "options", "expected"),
    [({}, [], "about $2,100 ($1,890 to $2,310)"),
     ({}, ["--rent", "2600"], "$2,600, the number you gave"),
     ({"current_rent": 1998}, [], "$1,998, collected now")],
)
def test_cli_picks_the_best_rent(tmp_path, capsys, changes, options, expected):
    file = tmp_path / "listing.txt"
    file.write_text(TEXT)
    assert read_main([str(file), "--rate", "0.065", *options], model=fake(**changes)) == 0
    output = capsys.readouterr().out
    assert expected in output
    assert ("At the low rent" in output) == ("about" in expected)
