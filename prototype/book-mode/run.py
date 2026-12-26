"""PROTOTYPE, throwaway: Book Mode page curl and sound. See README.md.

    .venv/bin/python prototype/book-mode/run.py

Fetches StPageFlip (pinned, checksum-verified), generates two sample PDFs and serves the
page on localhost. It uses the app's PDF.js (scripts/fetch_pdfjs.py) and nothing else
from the app.
"""

import argparse
import base64
import hashlib
import io
import json
import random
import sys
import tarfile
import textwrap
import urllib.request
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
PDFJS = HERE.parent.parent / "reader" / "web" / "pdfjs"
VENDOR = HERE / "vendor"
SAMPLES = HERE / "samples"
SOUNDS = HERE / "sounds"

FLIP_URL = "https://registry.npmjs.org/page-flip/-/page-flip-2.0.7.tgz"
FLIP_SHA512 = "96lQFUUz7r/LZzEUZJ3yBIMEKU9+m8HMFDzTvTdD6P7Ag/wXINjp9n0W7b4wanwnDbQETo4uNUoL3zMqpFxwGA=="

WORDS = (
    "the river house light morning quiet garden letter window road winter summer voice "
    "table paper story evening field stone water city bridge lamp door shadow harbour "
    "she he they walked waited remembered found carried opened listened turned slowly "
    "again before after beneath across toward without almost never always only still"
).split()


def fetch_page_flip() -> None:
    target = VENDOR / "page-flip.browser.js"
    if target.exists():
        return
    print("Downloading page-flip 2.0.7 ...")
    with urllib.request.urlopen(FLIP_URL) as response:
        data = response.read()
    if base64.b64encode(hashlib.sha512(data).digest()).decode() != FLIP_SHA512:
        sys.exit("page-flip: checksum mismatch")
    VENDOR.mkdir(exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        target.write_bytes(archive.extractfile("package/dist/js/page-flip.browser.js").read())


def text_pdf(path: Path, pages: int) -> None:
    rng = random.Random(7)
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page(width=396, height=612)
        if number == 1:
            page.draw_rect(page.rect, fill=(0.16, 0.22, 0.34))
            page.insert_text((48, 220), "A Sample Book", fontsize=34, fontname="tibo", color=(0.95, 0.9, 0.78))
            page.insert_text((48, 256), "for turning pages", fontsize=16, fontname="tiit", color=(0.95, 0.9, 0.78))
            continue
        words = " ".join(rng.choice(WORDS) for _ in range(330))
        lines = textwrap.wrap(words.capitalize() + ".", 62)[:36]
        page.insert_text((48, 44), f"Chapter {1 + number // 20}", fontsize=9, fontname="tiit")
        for row, line in enumerate(lines):
            page.insert_text((48, 76 + row * 13.6), line, fontsize=11, fontname="tiro")
        page.insert_text((190, 584), str(number), fontsize=10, fontname="tiro")
    doc.save(path, garbage=3, deflate=True)


def scanned_pdf(path: Path, source: Path, pages: int) -> None:
    original, doc = pymupdf.open(source), pymupdf.open()
    for number in range(pages):
        picture = original[number].get_pixmap(dpi=220, colorspace=pymupdf.csGRAY)
        page = doc.new_page(width=396, height=612)
        page.insert_image(page.rect, stream=picture.tobytes("jpeg", jpg_quality=80))
    doc.save(path)


def make_samples() -> None:
    SAMPLES.mkdir(exist_ok=True)
    text, scan = SAMPLES / "text.pdf", SAMPLES / "scan.pdf"
    if not text.exists():
        text_pdf(text, 400)
    if not scan.exists():
        scanned_pdf(scan, text, 80)


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map, ".mjs": "text/javascript", ".wasm": "application/wasm"}

    def translate_path(self, path):
        if path.startswith("/pdfjs/"):
            return str(PDFJS / Path(super().translate_path(path)).relative_to(HERE / "pdfjs"))
        return super().translate_path(path)

    def do_GET(self):
        if self.path.split("?")[0] != "/sounds.json":
            return super().do_GET()
        audio = {".wav", ".mp3", ".m4a", ".ogg"}
        names = sorted(f.relative_to(SOUNDS).as_posix() for f in SOUNDS.rglob("*") if f.suffix.lower() in audio)
        body = json.dumps(names).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=5178)
    port = parser.parse_args().port
    if not (PDFJS / "build" / "pdf.mjs").exists():
        sys.exit("PDF.js is missing: run .venv/bin/python scripts/fetch_pdfjs.py")
    fetch_page_flip()
    make_samples()
    SOUNDS.mkdir(exist_ok=True)
    print(f"Book Mode prototype: http://127.0.0.1:{port}/")
    ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(HERE))).serve_forever()


if __name__ == "__main__":
    main()
