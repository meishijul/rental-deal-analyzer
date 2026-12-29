"""Build the web page into build/site.

python scripts/build_site.py           build it
python scripts/build_site.py --serve   build it, then run it with Ollama as the reader

The page runs the same Python as the command line, through Pyodide. Everything is
copied into the site, so a visitor's browser never contacts another company.
"""

import argparse
import base64
import hashlib
import io
import json
import shutil
import sys
import tarfile
import urllib.request
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "build" / "site"
CACHE = ROOT / "build" / "cache"
sys.path.insert(0, str(ROOT / "src"))

from deal_analyzer import models  # noqa: E402
from deal_analyzer.listing import INSTRUCTIONS, SCHEMA, ListingError  # noqa: E402

FONTS = "https://registry.npmjs.org/@fontsource"
# npm package, its published SHA-512, the files we need and where they go.
PACKAGES = [
    (
        "https://registry.npmjs.org/pyodide/-/pyodide-314.0.8.tgz",
        "74Wq1kXOC+CCEzAfxuRAO701nAcCMLjf8NrwvWpu8S41dVMXwXmLQ05dYB+F4e46AdnGo0oq7YHSVUpHsoarLQ==",
        ["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip", "pyodide-lock.json"],
        "pyodide",
    ),
    (
        f"{FONTS}/barlow/-/barlow-6.0.1.tgz",
        "R2Ny0DEvXBv+xsdVCIC9AtH9ywYKYxKXc1pVtFNfv/3WfkMsWTIfS7sb1+qGaJYBxSDDvFv9dbnGw9361CJxXg==",
        ["files/barlow-latin-400-normal.woff2", "files/barlow-latin-600-normal.woff2", "LICENSE"],
        "fonts/barlow",
    ),
    (
        f"{FONTS}/barlow-condensed/-/barlow-condensed-6.0.1.tgz",
        "2eKw+wCV5bSfDEVaI2PRiNUD9Lyw3JaJgaINs9/wZ6QsEBUMx8If1WvwVH8SbFKqjVYEuuGNRnJiTsNQDeLAoA==",
        ["files/barlow-condensed-latin-600-normal.woff2", "LICENSE"],
        "fonts/barlow-condensed",
    ),
]


def download(url: str, sha512: str) -> bytes:
    """Get a pinned package, refusing anything that isn't the exact file we expect."""
    saved = CACHE / url.rsplit("/", 1)[1]
    if saved.exists():
        data = saved.read_bytes()
    else:
        with urllib.request.urlopen(url, timeout=120) as response:
            data = response.read()
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != sha512:
        raise SystemExit(f"{url} doesn't match its checksum, so the build stopped.")
    CACHE.mkdir(parents=True, exist_ok=True)
    saved.write_bytes(data)
    return data


def samples() -> dict:
    """Test listings, with the answers the model gave when it was scored on them."""
    saved = json.loads((ROOT / "web" / "samples.json").read_text())
    cases = {case["id"]: case for case in json.loads((ROOT / "evals" / "listings.json").read_text())}
    for sample in saved["samples"]:
        sample["text"] = cases[sample["id"]]["text"]
    return saved


def build() -> None:
    shutil.rmtree(SITE, ignore_errors=True)
    shutil.copytree(ROOT / "web", SITE)
    (SITE / "samples.json").write_text(json.dumps(samples()))
    for url, sha512, names, folder in PACKAGES:
        (SITE / folder).mkdir(parents=True)
        with tarfile.open(fileobj=io.BytesIO(download(url, sha512))) as archive:
            for name in names:
                content = archive.extractfile(f"package/{name}").read()
                (SITE / folder / Path(name).name).write_bytes(content)
    with zipfile.ZipFile(SITE / "analyzer.zip", "w", zipfile.ZIP_DEFLATED) as bundle:
        for path in sorted((ROOT / "src").rglob("*")):
            if path.suffix in (".py", ".csv"):
                bundle.write(path, path.relative_to(ROOT))
        # The no-AI reader on the page is the same one the README scores.
        bundle.write(ROOT / "evals" / "run.py", "evals/run.py")
    print(f"Built {SITE.relative_to(ROOT)}")


class Handler(SimpleHTTPRequestHandler):
    """The site, plus one address that passes a listing to Ollama."""

    def reply(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self) -> None:
        # Only this page may use the model, not other sites open in the browser.
        port = self.server.server_address[1]
        allowed = {f"http://localhost:{port}", f"http://127.0.0.1:{port}"}
        if self.path != "/api/read" or self.headers.get("Origin") not in allowed:
            return self.reply(404, {"error": "Not found."})
        text = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        try:
            self.reply(200, {"answer": models.ollama(INSTRUCTIONS, text, SCHEMA)})
        except ListingError as error:
            self.reply(502, {"error": str(error)})


def main() -> None:
    parser = argparse.ArgumentParser(description="Build the web page.")
    parser.add_argument("--serve", action="store_true", help="run it on this computer afterwards")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    build()
    if args.serve:
        server = ThreadingHTTPServer(("127.0.0.1", args.port), partial(Handler, directory=str(SITE)))
        print(f"Open http://localhost:{args.port} (Ctrl+C to stop)")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
