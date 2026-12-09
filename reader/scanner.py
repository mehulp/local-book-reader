"""The Library scanner: reconciles the Reader State with the PDFs under the Library Root.

Finds every `.pdf` (in any case) recursively, skipping Excluded Folders and every
dot-folder (which covers `.reader_state`). The Category is the first path segment, or
Uncategorized for a file directly in the Library Root.

A file replaced in place, with new content at the same relative path, hands its
Reading Position on to the new Book (ADR 0001): see `carry_overs`.

Each Book is inspected once (page count and Cover); a Book ID is derived from content,
so what's inside never changes. Unreadable files are recorded, never fatal. A file
that's missing or locked when inspected, or a Cover that can't be saved, records nothing
and is tried again on the next scan.
"""

import logging
import os
from collections.abc import Iterator
from pathlib import Path

from reader.config import Config
from reader.covers import Covers
from reader.fingerprint import book_id
from reader.inspection import UnreadablePdf, inspect_pdf
from reader.store import BookFileRecord, ReaderStateStore, StoredBook, path_key

UNCATEGORIZED = "Uncategorized"
PROGRESS_EVERY = 100  # Books between progress lines while inspecting

log = logging.getLogger(__name__)


def scan(config: Config, store: ReaderStateStore, covers: Covers) -> None:
    excluded = {_normalise(folder) for folder in config.excluded_folders}
    before = store.book_files()
    known_at = {path_key(rel_path): record for rel_path, record in before.items()}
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
            # Listed but can't be read: locked by a copy or a sync tool, or gone a moment
            # ago. Keep what the last scan knew, so its Book doesn't go Missing and a
            # replacement still carries over when the next scan can read it.
            if (known := known_at.get(path_key(rel_path))) is not None:
                records.append(known)
    store.replace_book_files(
        records, carry_overs({rel_path: record.book_id for rel_path, record in before.items()}, records)
    )
    _inspect_new_books(config, store, covers)


def _inspect_new_books(config: Config, store: ReaderStateStore, covers: Covers) -> None:
    pending = [
        book
        for book in store.books_with_files()
        if not (book.inspected and (book.unreadable or covers.has(book.book_id)))
    ]
    if pending:
        # Can take minutes for a whole Library (first start); background scanning is #9.
        log.info("Reading page counts and Covers of %d Books", len(pending))
    for done, book in enumerate(pending, start=1):
        _inspect(config, store, covers, book)
        if done % PROGRESS_EVERY == 0 or done == len(pending):
            log.info("Read %d of %d Books", done, len(pending))


def _inspect(config: Config, store: ReaderStateStore, covers: Covers, book: StoredBook) -> None:
    for rel_path in book.rel_paths:
        try:
            inspection = inspect_pdf(config.library_root / rel_path)
        except OSError:
            continue  # missing or locked right now: try another copy, or the next scan
        except UnreadablePdf:
            # A Book that read fine once has the same content still, so it stays readable.
            if not book.inspected:
                store.record_inspection(book.book_id, page_count=None)
            return
        try:
            covers.save(book.book_id, inspection.cover_jpeg)
        except OSError:
            pass  # the placeholder stands in, and the next scan tries again
        store.record_inspection(book.book_id, page_count=inspection.page_count)
        return


def carry_overs(before: dict[str, str], now: list[BookFileRecord]) -> list[tuple[str, str]]:
    """(old, new) Book ID pairs whose Reading Position moves: a Book ID that has just
    appeared, at exactly the relative path of a Book that has just disappeared. `before`
    maps each relative path to its Book ID as of the last scan."""
    old_at = {path_key(rel_path): old for rel_path, old in before.items()}
    present_before = set(before.values())
    present_now = {record.book_id for record in now}
    pairs = []
    for record in now:
        old = old_at.get(path_key(record.rel_path))
        if (
            old is not None
            and old != record.book_id
            and old not in present_now  # the old Book has no other Book File left
            and record.book_id not in present_before  # and the new one is new here
        ):
            pairs.append((old, record.book_id))
    return pairs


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
                if not entry.name.startswith(".") and path_key(rel_path) not in excluded:
                    pending.append((Path(entry.path), rel_path))
            elif entry.is_file() and entry.name.lower().endswith(".pdf"):
                yield Path(entry.path), rel_path


def _normalise(folder: str) -> str:
    return path_key(folder.replace("\\", "/").strip("/"))
