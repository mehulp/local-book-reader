"""Builds sample Libraries on disk for tests.

Tests describe a Library in domain terms ("a Book in Fiction, a copy in Non-fiction,
something in an Excluded Folder") and this builder writes the files. Nothing here ever
touches the real library drive.
"""

import os
import shutil
import time
from datetime import datetime
from pathlib import Path

import pymupdf


SETTLED_FOR = 3600  # seconds: what every file written here looks like by default


class SampleLibrary:
    """Every file written here looks as if it was copied in an hour ago, long enough for
    a scan to take it. `age` makes one look as if it's still being written."""

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def pdf(
        self,
        rel_path: str,
        pages: int = 1,
        text: str | None = None,
        password: str | None = None,
        owner_password: str | None = None,
        page_size: tuple[float, float] = (595, 842),
        page_sizes: dict[int, tuple[float, float]] | None = None,
        bookmarks: int = 0,
    ) -> Path:
        """Write a real PDF. Each page carries `text` (default: the file's name) and its
        page number, so different rel_paths give different content. With `password`,
        the PDF can't be opened without it. With only `owner_password`, it opens freely
        but forbids printing, copying and editing. `page_size` is (width, height) in
        points; the default is A4. `page_sizes` overrides it for some pages, by page
        number. `bookmarks` adds that many outline entries."""
        path = self._prepare(rel_path)
        label = text if text is not None else Path(rel_path).stem
        doc = pymupdf.open()
        for number in range(1, pages + 1):
            width, height = (page_sizes or {}).get(number, page_size)
            page = doc.new_page(width=width, height=height)
            page.insert_text((72, 72), f"{label} - page {number}", fontsize=14)
        _add_bookmarks(doc, bookmarks)
        if password:
            doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
        elif owner_password:
            doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw=owner_password, permissions=0)
        else:
            doc.save(path)
        doc.close()
        return self._settled(path)

    def pdf_with_own_font(self, rel_path: str, text: str) -> Path:
        """A one-page A4 PDF whose text is set in a font embedded in the file, as most
        books' are (`pdf` leaves its font to the viewer)."""
        path = self._prepare(rel_path)
        doc = pymupdf.open()
        page = doc.new_page(width=595, height=842)
        page.insert_font(fontname="own", fontbuffer=pymupdf.Font("tiit").buffer)
        page.insert_text((60, 200), text, fontsize=26, fontname="own")
        doc.save(path)
        doc.close()
        return self._settled(path)

    def scanned_pdf(
        self,
        rel_path: str,
        pages: int = 1,
        dpi: int = 150,
        ocr_text: str | None = None,
        bookmarks: int = 0,
        strips: int = 1,
        background_dpi: int | None = None,
        rotated: bool = False,
    ) -> Path:
        """A PDF whose A4 pages are pictures, as from a scanner: each page greyscale
        image at `dpi`, covering it, different for each rel_path. With `ocr_text`, each
        page also carries it as invisible text, as OCR software adds. `strips` cuts each
        page's picture into that many bands, as some scanners store them. With
        `background_dpi`, a second, coarser picture lies under it, as in a layered (MRC)
        scan. `rotated` stores each picture on its side, turned a quarter to show."""
        path = self._prepare(rel_path)
        doc = pymupdf.open()
        seed = sum(rel_path.encode())
        for number in range(1, pages + 1):
            page = doc.new_page(width=595, height=842)
            if background_dpi:
                page.insert_image(page.rect, pixmap=_picture(595, 842, background_dpi, seed, number))
            band = 842 / strips
            for strip in range(strips):
                rect = pymupdf.Rect(0, strip * band, 595, (strip + 1) * band)
                if rotated:
                    picture = _picture(rect.height, rect.width, dpi, seed, number)
                    page.insert_image(rect, pixmap=picture, rotate=90)
                else:
                    page.insert_image(rect, pixmap=_picture(rect.width, rect.height, dpi, seed + strip, number))
            if ocr_text:
                page.insert_text((72, 72), ocr_text, fontsize=14, render_mode=3)
        _add_bookmarks(doc, bookmarks)
        doc.save(path, deflate=True)
        doc.close()
        return self._settled(path)

    def truncated_pdf(self, rel_path: str, keep_bytes: int = 100) -> Path:
        """A PDF cut off right after its start, as from a download that barely began.
        Nothing is left to repair, so it can't be opened. (Milder truncation is often
        repaired on open and then counts as readable.)"""
        path = self.pdf(rel_path, pages=5)
        path.write_bytes(path.read_bytes()[:keep_bytes])
        return self._settled(path)

    def file(self, rel_path: str, content: bytes = b"") -> Path:
        """Write a file with exact bytes (EPUB/CSV siblings, or large .pdf files used only
        to exercise the Book ID)."""
        path = self._prepare(rel_path)
        path.write_bytes(content)
        return self._settled(path)

    def copy(self, source_rel_path: str, target_rel_path: str) -> Path:
        """Byte-identical copy of an existing file."""
        target = self._prepare(target_rel_path)
        shutil.copyfile(self.root / source_rel_path, target)
        return self._settled(target)

    def age(self, rel_path: str, seconds: float) -> Path:
        """Make a file look as if it was last written `seconds` ago: a few seconds for one
        still being copied in, or `SETTLED_FOR` for one that has since settled."""
        return self._stamp(rel_path, time.time_ns() - int(seconds * 1e9))

    def dated(self, rel_path: str, when: datetime) -> Path:
        """Give a file this last-written time."""
        return self._stamp(rel_path, int(when.timestamp()) * 10**9)

    def _stamp(self, rel_path: str, mtime_ns: int) -> Path:
        path = self.root / rel_path
        os.utime(path, ns=(mtime_ns, mtime_ns))
        return path

    def bytes_of(self, rel_path: str) -> bytes:
        return (self.root / rel_path).read_bytes()

    def _settled(self, path: Path) -> Path:
        return self.age(str(path.relative_to(self.root)), SETTLED_FOR)

    def _prepare(self, rel_path: str) -> Path:
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


def _add_bookmarks(doc: "pymupdf.Document", count: int) -> None:
    if count:
        doc.set_toc([[1, f"Chapter {n}", min(n, doc.page_count)] for n in range(1, count + 1)])


def _picture(width: float, height: float, dpi: int, seed: int, number: int) -> "pymupdf.Pixmap":
    """A white greyscale picture of `width` x `height` points at `dpi`, with a little ink
    that differs by `seed` and page `number`."""
    pixmap = pymupdf.Pixmap(pymupdf.csGRAY, pymupdf.IRect(0, 0, round(width / 72 * dpi), round(height / 72 * dpi)), False)
    pixmap.clear_with(255)
    for offset in range(20):
        pixmap.set_pixel((seed + offset * 7) % pixmap.width, (number * 13 + offset) % pixmap.height, (0,))
    return pixmap
