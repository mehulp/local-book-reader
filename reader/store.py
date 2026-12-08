"""The Reader State store: SQLite (WAL) inside the Library Root (ADR 0002).

Paths are stored relative to the Library Root, with forward slashes, and compared
case-insensitively (Windows file names are), so a case-only rename is not a move.
"""

import sqlite3
import threading
from dataclasses import dataclass
from pathlib import Path

# Append only: each entry migrates the schema from version N to N + 1.
MIGRATIONS = [
    """
    CREATE TABLE books (
        book_id TEXT PRIMARY KEY,
        format  TEXT NOT NULL
    );
    CREATE TABLE book_files (
        rel_path TEXT PRIMARY KEY COLLATE NOCASE,
        book_id  TEXT NOT NULL REFERENCES books (book_id),
        size     INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        category TEXT NOT NULL
    );
    CREATE INDEX book_files_by_book ON book_files (book_id);
    """,
]


@dataclass(frozen=True)
class BookFileRecord:
    rel_path: str
    book_id: str
    size: int
    mtime_ns: int
    category: str


@dataclass(frozen=True)
class StoredBook:
    book_id: str
    rel_paths: tuple[str, ...]  # sorted, case-insensitively
    categories: tuple[str, ...]  # sorted, distinct


class ReaderStateStore:
    def __init__(self, database: Path):
        database.parent.mkdir(exist_ok=True)  # never creates the Library Root itself
        self._lock = threading.Lock()
        self._db = sqlite3.connect(database, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def replace_book_files(self, files: list[BookFileRecord]) -> None:
        """Record exactly these Book Files as what is on disk now. Books are never
        deleted: a Book that loses all its files stays known."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM book_files")
            self._db.executemany(
                "INSERT OR IGNORE INTO books (book_id, format) VALUES (?, 'pdf')",
                [(file.book_id,) for file in files],
            )
            self._db.executemany(
                "INSERT OR REPLACE INTO book_files (rel_path, book_id, size, mtime_ns, category)"
                " VALUES (?, ?, ?, ?, ?)",
                [(f.rel_path, f.book_id, f.size, f.mtime_ns, f.category) for f in files],
            )

    def books_with_files(self) -> list[StoredBook]:
        with self._lock:
            rows = self._db.execute(
                "SELECT book_id, rel_path, category FROM book_files"
                " ORDER BY book_id, rel_path COLLATE NOCASE"
            ).fetchall()
        grouped: dict[str, tuple[list[str], set[str]]] = {}
        for book_id, rel_path, category in rows:
            paths, categories = grouped.setdefault(book_id, ([], set()))
            paths.append(rel_path)
            categories.add(category)
        return [
            StoredBook(book_id, tuple(paths), tuple(sorted(categories)))
            for book_id, (paths, categories) in grouped.items()
        ]

    def rel_paths_of(self, book_id: str) -> list[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT rel_path FROM book_files WHERE book_id = ? ORDER BY rel_path COLLATE NOCASE",
                (book_id,),
            ).fetchall()
        return [rel_path for (rel_path,) in rows]

    def _migrate(self) -> None:
        with self._lock:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            for target, script in enumerate(MIGRATIONS[version:], start=version + 1):
                self._db.executescript(f"BEGIN; {script} PRAGMA user_version = {target}; COMMIT;")
