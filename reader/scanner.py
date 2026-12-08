"""The Library scanner: reconciles the Reader State with the PDFs under the Library Root.

Finds every `.pdf` (in any case) recursively, skipping Excluded Folders and every
dot-folder (which covers `.reader_state`). The Category is the first path segment, or
Uncategorized for a file directly in the Library Root.
"""

import os
from collections.abc import Iterator
from pathlib import Path

from reader.config import Config
from reader.fingerprint import book_id
from reader.store import BookFileRecord, ReaderStateStore

UNCATEGORIZED = "Uncategorized"


def scan(config: Config, store: ReaderStateStore) -> None:
    excluded = {_normalise(folder) for folder in config.excluded_folders}
    records = []
    for path, rel_path in _pdfs_under(config.library_root, excluded):
        try:
            stat = path.stat()
            records.append(
                BookFileRecord(
                    rel_path=rel_path,
                    book_id=book_id(path),
                    size=stat.st_size,
                    mtime_ns=stat.st_mtime_ns,
                    category=category_of(rel_path),
                )
            )
        except OSError:
            continue  # vanished or unreadable mid-scan; a later scan picks it up
    store.replace_book_files(records)


def category_of(rel_path: str) -> str:
    folder, separator, _ = rel_path.partition("/")
    return folder if separator else UNCATEGORIZED


def _pdfs_under(root: Path, excluded: set[str]) -> Iterator[tuple[Path, str]]:
    pending = [(root, "")]
    while pending:
        directory, rel_dir = pending.pop()
        try:
            entries = list(os.scandir(directory))
        except OSError:
            continue
        for entry in entries:
            rel_path = f"{rel_dir}/{entry.name}" if rel_dir else entry.name
            if entry.is_dir(follow_symlinks=False):
                if not entry.name.startswith(".") and rel_path.casefold() not in excluded:
                    pending.append((Path(entry.path), rel_path))
            elif entry.is_file() and entry.name.lower().endswith(".pdf"):
                yield Path(entry.path), rel_path


def _normalise(folder: str) -> str:
    return folder.replace("\\", "/").strip("/").casefold()
