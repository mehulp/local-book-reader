"""What the Shelf shows from inside a PDF: its real page count and a Cover of page 1.

A PDF is unreadable when it can't be opened, needs a password, has no pages, or its
first page won't render. Damaged files that MuPDF repairs on open count as readable:
plenty of real-world PDFs have minor damage and read fine.

A file that's missing or locked right now is not unreadable: that raises OSError, so the
caller can try again later. MuPDF reports a locked file just as it does a damaged one,
so after any failure the file is opened again to tell the two apart.
"""

from dataclasses import dataclass
from pathlib import Path

import pymupdf

pymupdf.TOOLS.mupdf_display_errors(False)  # damaged files are expected; we report them ourselves
pymupdf.TOOLS.mupdf_display_warnings(False)

COVER_WIDTH = 300
COVER_MAX_HEIGHT = 600  # an odd page shape still gets a Cover of ordinary size


@dataclass(frozen=True)
class Inspection:
    page_count: int
    cover_jpeg: bytes


class UnreadablePdf(Exception):
    pass


def inspect_pdf(path: Path) -> Inspection:
    try:
        with pymupdf.open(path) as document:  # closes the file when done
            if document.needs_pass:
                raise UnreadablePdf("needs a password")
            if document.page_count == 0:
                raise UnreadablePdf("has no pages")
            first_page = document[0]
            width, height = first_page.rect.width, first_page.rect.height
            if width <= 0 or height <= 0:
                raise UnreadablePdf("first page has no size")
            zoom = min(COVER_WIDTH / width, COVER_MAX_HEIGHT / height)
            pixmap = first_page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            return Inspection(document.page_count, pixmap.tobytes("jpg", jpg_quality=80))
    except UnreadablePdf:
        raise
    except Exception as error:  # MuPDF raises many types for damaged files
        _raise_if_unavailable(path)
        raise UnreadablePdf(str(error)) from error


def _raise_if_unavailable(path: Path) -> None:
    """Raise OSError if the file is missing, locked, or on a drive that has gone away."""
    with path.open("rb") as handle:
        handle.read(1)
