"""What tells copies of a Book apart (#23): size, page count, whether the pages are real
text or scanned pictures (and the scans' dpi), how much text it holds, and how many
bookmarks it has.

Worked out only when a set of Books sharing a Title and Author is compared, never during
a Scan. A Book ID is derived from content, so a Book's facts never change once known.
"""

import statistics
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from reader.inspection import UnreadablePdf

SAMPLE_PAGES = 40  # pages looked at for pictures; text is counted on every page
COVERING = 0.5  # an image over at least this share of a page makes it a scanned page


@dataclass(frozen=True)
class BookFacts:
    size: int
    page_count: int
    kind: str  # "text" or "scan"
    scan_dpi: int | None  # a scan's typical resolution
    text_chars: int  # characters of text, not counting spaces: a scan's OCR layer counts
    bookmarks: int  # outline entries


def book_facts(path: Path) -> BookFacts:
    """Raises UnreadablePdf if the PDF can't be read, OSError if the file can't be."""
    size = path.stat().st_size
    try:
        document = pymupdf.open(path)
    except Exception as error:  # MuPDF raises many types for damaged files
        raise UnreadablePdf(str(error)) from error
    with document:
        if document.needs_pass or document.page_count == 0:
            raise UnreadablePdf("needs a password, or has no pages")
        text_chars = sum(len("".join(page.get_text().split())) for page in document)
        step = max(1, document.page_count // SAMPLE_PAGES)
        sampled = range(0, document.page_count, step)
        dpis = [dpi for index in sampled if (dpi := _scan_dpi(document[index])) is not None]
        scan = len(dpis) * 2 > len(sampled)
        return BookFacts(
            size=size,
            page_count=document.page_count,
            kind="scan" if scan else "text",
            scan_dpi=round(statistics.median(dpis)) if scan else None,
            text_chars=text_chars,
            bookmarks=len(document.get_toc(simple=True)),
        )


def _scan_dpi(page: "pymupdf.Page") -> float | None:
    """The resolution of a picture covering most of the page, if there is one."""
    area = page.rect.width * page.rect.height
    for image in page.get_image_info():
        box = pymupdf.Rect(image["bbox"])
        if area > 0 and box.width > 0 and box.width * box.height >= COVERING * area:
            return image["width"] / (box.width / 72)
    return None
