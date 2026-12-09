"""Cached Covers, one image per Book, in the Reader State's covers folder (ADR 0002).

A Book ID is derived from content, so a Book's Cover never changes once made.
"""

import os
from pathlib import Path


class Covers:
    def __init__(self, directory: Path):
        self._directory = directory
        directory.mkdir(exist_ok=True)

    def path(self, book_id: str) -> Path:
        return self._directory / f"{book_id}.jpg"

    def has(self, book_id: str) -> bool:
        return self.path(book_id).is_file()

    def save(self, book_id: str, jpeg: bytes) -> None:
        target = self.path(book_id)
        partial = target.with_suffix(".partial")
        partial.write_bytes(jpeg)
        os.replace(partial, target)  # never leaves a half-written Cover behind
