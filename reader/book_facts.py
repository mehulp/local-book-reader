"""What tells copies of a Book apart (#23): size, page count, whether the pages are real
text or scanned pictures (and the scans' dpi), how much text it holds, and how many
bookmarks it has.

Worked out only when a set of Books sharing a Title and Author is compared, never during
a Scan. A Book ID is derived from content, so a Book's facts never change once known.
"""

import math
import statistics
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from reader.inspection import UnreadablePdf

SAMPLE_PAGES = 40  # pages looked at for pictures; text is counted on every page
COVERING = 0.5  # pictures over at least this share of a page make it a scanned page
SHARE_OF_PAGE = 0.1  # a picture smaller than this share of its page is not part of a scan


@dataclass(frozen=True)
class BookFacts:
    size: int
    page_count: int
    kind: str  # "text" or "scan"
    scan_dpi: int | None  # a scan's typical resolution
    text_chars: int  # characters of text, not counting spaces: a scan's OCR layer counts
    bookmarks: int  # outline entries


def book_facts(path: Path) -> BookFacts:
    """Raises UnreadablePdf if the PDF can't be read, OSError if the file can't be. A
    damaged page counts as having no text and no pictures, rather than spoil the rest."""
    size = path.stat().st_size
    try:
        document = pymupdf.open(path)
    except Exception as error:  # MuPDF raises many types for damaged files
        raise UnreadablePdf(str(error)) from error
    with document:
        if document.needs_pass or document.page_count == 0:
            raise UnreadablePdf("needs a password, or has no pages")
        count = document.page_count
        text_chars = sum(_text_chars(document, index) for index in range(count))
        sampled = _spread(count, SAMPLE_PAGES)
        dpis = [dpi for index in sampled if (dpi := _scan_dpi(document, index)) is not None]
        scan = len(dpis) * 2 > len(sampled)
        try:
            bookmarks = len(document.get_toc(simple=True))
        except Exception:  # a damaged outline
            bookmarks = 0
        return BookFacts(
            size=size,
            page_count=count,
            kind="scan" if scan else "text",
            scan_dpi=round(statistics.median(dpis)) if scan else None,
            text_chars=text_chars,
            bookmarks=bookmarks,
        )


def _spread(count: int, most: int) -> list[int]:
    """At most `most` page indexes, spread evenly from the first page to the last."""
    taken = min(most, count)
    return sorted({index * (count - 1) // max(1, taken - 1) for index in range(taken)})


def _text_chars(document: "pymupdf.Document", index: int) -> int:
    try:
        return len("".join(document[index].get_text().split()))
    except Exception:  # a damaged page
        return 0


def _scan_dpi(document: "pymupdf.Document", index: int) -> float | None:
    """If pictures cover most of the page, as a scanner's do, the resolution of the
    sharpest of them; otherwise None. A scan may be stored in bands or tiles, in layers
    of different resolution (MRC), or on its side, so every picture that covers a fair
    share of the page counts, and each is measured along its own width as shown."""
    try:
        page = document[index]
        area = page.rect.width * page.rect.height
        covered, sharpest = 0.0, None
        for image in page.get_image_info():
            box = pymupdf.Rect(image["bbox"]) & page.rect
            if area <= 0 or box.is_empty or box.width * box.height < SHARE_OF_PAGE * area:
                continue  # a logo or an ornament, not the page itself
            covered += box.width * box.height
            shown = math.hypot(image["transform"][0], image["transform"][1])  # points its width spans
            if shown > 0:
                dpi = image["width"] / (shown / 72)
                sharpest = dpi if sharpest is None else max(sharpest, dpi)
        return sharpest if area > 0 and covered >= COVERING * area else None
    except Exception:  # a damaged page
        return None
