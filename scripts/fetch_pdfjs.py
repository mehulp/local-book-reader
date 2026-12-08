"""Download the pinned PDF.js prebuilt viewer and unpack it where the app serves it.

The viewer is never fetched at runtime: run this once after cloning (and by the deploy
step). The archive is checked against a pinned SHA-256 before it is unpacked.
"""

import hashlib
import io
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "6.5.438"
SHA256 = "fcbe9ba21d9911843e3502adc178a7f549a524a4055f887bedc942e5490c6ba1"
URL = f"https://github.com/mozilla/pdf.js/releases/download/v{VERSION}/pdfjs-{VERSION}-dist.zip"

TARGET = Path(__file__).resolve().parent.parent / "reader" / "web" / "pdfjs"
STAMP = TARGET / ".version"


def main() -> int:
    if STAMP.exists() and STAMP.read_text().strip() == VERSION:
        print(f"PDF.js {VERSION} already present at {TARGET}")
        return 0

    print(f"Downloading PDF.js {VERSION} ...")
    with urllib.request.urlopen(URL) as response:
        data = response.read()

    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        print(f"Checksum mismatch: expected {SHA256}, got {digest}", file=sys.stderr)
        return 1

    if TARGET.exists():
        shutil.rmtree(TARGET)
    TARGET.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(TARGET)
    STAMP.write_text(VERSION)
    print(f"PDF.js {VERSION} unpacked to {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
