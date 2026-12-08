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

    def pdf(self, rel_path: str, pages: int = 1, text: str | None = None) -> Path:
        """Write a real PDF. Each page carries `text` (default: the file's name) and its
        page number, so different rel_paths give different content."""
        path = self._prepare(rel_path)
        label = text if text is not None else Path(rel_path).stem
        doc = pymupdf.open()
        for number in range(1, pages + 1):
            page = doc.new_page()
            page.insert_text((72, 72), f"{label} - page {number}", fontsize=14)
        doc.save(path)
        doc.close()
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
