"""Builds sample Libraries on disk for tests.

Tests describe a Library in domain terms ("a Book in Fiction, a copy in Non-fiction,
something in an Excluded Folder") and this builder writes the files. Nothing here ever
touches the real library drive.
"""

import shutil
from pathlib import Path

import pymupdf


class SampleLibrary:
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
    ) -> Path:
        """Write a real PDF. Each page carries `text` (default: the file's name) and its
        page number, so different rel_paths give different content. With `password`,
        the PDF can't be opened without it. With only `owner_password`, it opens freely
        but forbids printing, copying and editing. `page_size` is (width, height) in
        points; the default is A4. `page_sizes` overrides it for some pages, by page
        number."""
        path = self._prepare(rel_path)
        label = text if text is not None else Path(rel_path).stem
        doc = pymupdf.open()
        for number in range(1, pages + 1):
            width, height = (page_sizes or {}).get(number, page_size)
            page = doc.new_page(width=width, height=height)
            page.insert_text((72, 72), f"{label} - page {number}", fontsize=14)
        if password:
            doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password, owner_pw=password)
        elif owner_password:
            doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw=owner_password, permissions=0)
        else:
            doc.save(path)
        doc.close()
        return path

    def truncated_pdf(self, rel_path: str, keep_bytes: int = 100) -> Path:
        """A PDF cut off right after its start, as from a download that barely began.
        Nothing is left to repair, so it can't be opened. (Milder truncation is often
        repaired on open and then counts as readable.)"""
        path = self.pdf(rel_path, pages=5)
        path.write_bytes(path.read_bytes()[:keep_bytes])
        return path

    def file(self, rel_path: str, content: bytes = b"") -> Path:
        """Write a file with exact bytes (EPUB/CSV siblings, or large .pdf files used only
        to exercise the Book ID)."""
        path = self._prepare(rel_path)
        path.write_bytes(content)
        return path

    def copy(self, source_rel_path: str, target_rel_path: str) -> Path:
        """Byte-identical copy of an existing file."""
        target = self._prepare(target_rel_path)
        shutil.copyfile(self.root / source_rel_path, target)
        return target

    def bytes_of(self, rel_path: str) -> bytes:
        return (self.root / rel_path).read_bytes()

    def _prepare(self, rel_path: str) -> Path:
        path = self.root / rel_path
        path.parent.mkdir(parents=True, exist_ok=True)
        return path
