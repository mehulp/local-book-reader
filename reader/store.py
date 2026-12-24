"""The Reader State store: SQLite (WAL) inside the Library Root (ADR 0002).

Paths are stored relative to the Library Root, with forward slashes, and compared
case-insensitively (Windows file names are), so a case-only rename is not a move.
"""

import sqlite3
import string
import threading
from collections.abc import Callable, Collection, Sequence
import dataclasses
from dataclasses import dataclass
from pathlib import Path

from reader.reading_status import ReadingStatus, reading_status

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
    """
    ALTER TABLE books ADD COLUMN inspected  INTEGER NOT NULL DEFAULT 0;
    ALTER TABLE books ADD COLUMN page_count INTEGER;
    ALTER TABLE books ADD COLUMN unreadable INTEGER NOT NULL DEFAULT 0;
    """,
    """
    CREATE TABLE reading_positions (
        book_id       TEXT PRIMARY KEY REFERENCES books (book_id),
        format        TEXT NOT NULL,
        locator_type  TEXT NOT NULL,
        locator_value TEXT NOT NULL,
        zoom          TEXT NOT NULL,
        scroll_ratio  REAL NOT NULL,
        last_read_at  TEXT NOT NULL,
        writer        TEXT NOT NULL,
        sequence      INTEGER NOT NULL
    );
    """,
    """
    CREATE TABLE reader_tabs (
        tab_order INTEGER PRIMARY KEY,
        book_id   TEXT NOT NULL UNIQUE REFERENCES books (book_id)
    );
    CREATE TABLE reader_tab_set (
        id             INTEGER PRIMARY KEY CHECK (id = 1),
        active_book_id TEXT REFERENCES books (book_id),
        writer         TEXT NOT NULL,
        sequence       INTEGER NOT NULL
    );
    """,
    """
    ALTER TABLE reading_positions ADD COLUMN started INTEGER NOT NULL DEFAULT 0;
    UPDATE reading_positions SET started = 1
        WHERE locator_type = 'page' AND CAST(locator_value AS INTEGER) > 1;
    ALTER TABLE reader_tabs ADD COLUMN joined_at TEXT;  -- set at every launch, see restart_tab_minutes
    """,
    """
    CREATE TABLE carried_over (
        old_book_id TEXT PRIMARY KEY REFERENCES books (book_id),
        new_book_id TEXT NOT NULL REFERENCES books (book_id)
    );
    """,
    """
    CREATE TABLE move_actions (
        action_id INTEGER PRIMARY KEY AUTOINCREMENT,  -- never reused: a stale Undo must find nothing
        book_id   TEXT NOT NULL REFERENCES books (book_id),
        folder    TEXT NOT NULL,
        moved_at  TEXT NOT NULL
    );
    CREATE TABLE moved_files (
        action_id     INTEGER NOT NULL REFERENCES move_actions (action_id) ON DELETE CASCADE,
        from_rel_path TEXT NOT NULL,
        to_rel_path   TEXT NOT NULL,
        size          INTEGER NOT NULL,
        mtime_ns      INTEGER NOT NULL
    );
    CREATE INDEX moved_files_by_action ON moved_files (action_id);
    """,
    # No row: never decided. 'cleared': the reader unmarked it, so seeding leaves it alone.
    """
    CREATE TABLE finished_marks (
        book_id   TEXT PRIMARY KEY REFERENCES books (book_id),
        state     TEXT NOT NULL CHECK (state IN ('finished', 'cleared')),
        marked_by TEXT NOT NULL CHECK (marked_by IN ('reader', 'seeding')),
        marked_at TEXT NOT NULL
    );
    """,
    # A typed Locator, as a Reading Position's (ADR 0005). The Note is for #39.
    """
    CREATE TABLE bookmarks (
        bookmark_id   INTEGER PRIMARY KEY AUTOINCREMENT,
        book_id       TEXT NOT NULL REFERENCES books (book_id),
        format        TEXT NOT NULL,
        locator_type  TEXT NOT NULL,
        locator_value TEXT NOT NULL,
        label         TEXT NOT NULL,
        note          TEXT NOT NULL DEFAULT '',
        created_at    TEXT NOT NULL,
        updated_at    TEXT NOT NULL
    );
    CREATE INDEX bookmarks_by_book ON bookmarks (book_id);
    """,
]

_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def path_key(rel_path: str) -> str:
    """How the Reader State compares relative paths: as SQLite's NOCASE does, folding
    A-Z only. (Folding more, as str.casefold does, would make "Straße" and "Strasse"
    one path.)"""
    return rel_path.translate(_ASCII_LOWER)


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
    inspected: bool  # page count and Cover read (or found unreadable)
    page_count: int | None
    unreadable: bool
    started: bool  # its Reading Position says it has really been read (see StoredPosition)
    finished: bool  # it carries a Finished mark
    modified_ns: int  # when its latest Book File was last written (Date modified)

    @property
    def reading_status(self) -> ReadingStatus:
        return reading_status(self.finished, self.started)


@dataclass(frozen=True)
class StoredPosition:
    """A Reading Position as stored: a typed Locator, never a bare page (ADR 0005)."""

    format: str
    locator_type: str
    locator_value: str
    zoom: str
    scroll_ratio: float
    last_read_at: str  # ISO 8601, UTC
    writer: str  # one page load of the reader
    sequence: int  # that writer's saves, in the order it made them
    started: bool = False  # sticky: the Book has really been read, not just glanced at


BOOKMARK_FIELDS = "format, locator_type, locator_value, label, note, created_at, updated_at"
BOOKMARK_COLUMNS = f"bookmark_id, {BOOKMARK_FIELDS}"
MAX_ROW_ID = 2**63 - 1  # SQLite's largest INTEGER: a bigger id names no Bookmark
# A save that moved replaces the saved place, unless its writer has already saved a later one.
PLACE_UPDATE = (
    "format = excluded.format, locator_type = excluded.locator_type,"
    " locator_value = excluded.locator_value, zoom = excluded.zoom,"
    " scroll_ratio = excluded.scroll_ratio, last_read_at = excluded.last_read_at,"
    " writer = excluded.writer, sequence = excluded.sequence"
    " WHERE excluded.writer != reading_positions.writer"
    " OR excluded.sequence > reading_positions.sequence"
)


@dataclass(frozen=True)
class StoredBookmark:
    """A page saved in a Book, with a label and a Note (plain text, maybe empty): a typed
    Locator, never a bare page (ADR 0005)."""

    bookmark_id: int | None  # None until the store has kept it
    format: str
    locator_type: str
    locator_value: str
    label: str
    note: str
    created_at: str  # ISO 8601, UTC
    updated_at: str


@dataclass(frozen=True)
class MovedFile:
    source: str  # where the Book File was, relative to the Library Root
    target: str  # where it went
    size: int  # as it was when moved
    mtime_ns: int


@dataclass(frozen=True)
class MoveRecord:
    """Every Book File of one Book, moved out of the Library at once (ADR 0006)."""

    action_id: int
    book_id: str
    folder: str
    moved_at: str  # ISO 8601, UTC
    files: tuple[MovedFile, ...]


@dataclass(frozen=True)
class ReaderTabs:
    book_ids: tuple[str, ...]  # in tab order
    active: str | None  # None: the Shelf is showing


class ReaderStateStore:
    def __init__(self, database: Path):
        database.parent.mkdir(exist_ok=True)  # never creates the Library Root itself
        # Reentrant, so one method can build on others in a single step: a scan running
        # in its own thread can never fall between them.
        self._lock = threading.RLock()
        self._db = sqlite3.connect(database, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode = WAL")
        self._db.execute("PRAGMA foreign_keys = ON")
        self._migrate()

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def book_files(self) -> dict[str, BookFileRecord]:
        """Every Book File as of the last scan, by relative path."""
        with self._lock:
            rows = self._db.execute("SELECT rel_path, book_id, size, mtime_ns, category FROM book_files").fetchall()
        return {row[0]: BookFileRecord(*row) for row in rows}

    def replace_book_files(
        self,
        files: list[BookFileRecord],
        carry_overs: Sequence[tuple[str, str]],
        seed_finished: Collection[str],
        now: str,
    ) -> list[str]:
        """Record exactly these Book Files as what is on disk now. Books are never
        deleted: a Book that loses all its files stays known.

        Gives back the Book IDs this added: Books not known before, other than a new Book
        that took over an old one in a carry-over (a file replaced in place).

        For each (old, new) pair in `carry_overs`, the new Book gets a copy of the old
        one's Reading Position, Finished mark and Bookmarks, and takes over its Reader Tab,
        unless it has its own. The old Book, now Missing, keeps them in case its content comes back.

        Then each Book in `seed_finished` (one in a Read Folder) is seeded (see
        _seed_finished), after the carry-overs, so a mark just carried over counts as its
        own. All in one step, so the Shelf never shows such a Book without its mark."""
        with self._lock, self._db:
            known = {book_id for (book_id,) in self._db.execute("SELECT book_id FROM books")}
            took_over = {new for _, new in carry_overs}
            added = list(dict.fromkeys(f.book_id for f in files if f.book_id not in known | took_over))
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
            for old, new in carry_overs:
                # OR IGNORE: a Book that already has a position, or a tab, keeps its own.
                self._db.execute(
                    "INSERT OR IGNORE INTO reading_positions (book_id, format, locator_type,"
                    " locator_value, zoom, scroll_ratio, last_read_at, writer, sequence, started)"
                    " SELECT ?, format, locator_type, locator_value, zoom, scroll_ratio,"
                    " last_read_at, writer, sequence, started FROM reading_positions WHERE book_id = ?",
                    (new, old),
                )
                self._db.execute(
                    "INSERT OR IGNORE INTO finished_marks (book_id, state, marked_by, marked_at)"
                    " SELECT ?, state, marked_by, marked_at FROM finished_marks WHERE book_id = ?",
                    (new, old),
                )
                self._db.execute(
                    f"INSERT INTO bookmarks (book_id, {BOOKMARK_FIELDS}) SELECT ?, {BOOKMARK_FIELDS}"
                    " FROM bookmarks WHERE book_id = ?"
                    " AND NOT EXISTS (SELECT 1 FROM bookmarks WHERE book_id = ?) ORDER BY bookmark_id",
                    (new, old, new),
                )
                self._db.execute(
                    "INSERT OR REPLACE INTO carried_over (old_book_id, new_book_id) VALUES (?, ?)", (old, new)
                )
                self._db.execute("UPDATE OR IGNORE reader_tabs SET book_id = ? WHERE book_id = ?", (new, old))
                self._db.execute(
                    "UPDATE reader_tab_set SET active_book_id = ? WHERE active_book_id = ?"
                    " AND ? NOT IN (SELECT book_id FROM reader_tabs)",
                    (new, old, old),
                )
            self._seed_finished(seed_finished, now)
        return added

    def _seed_finished(self, book_ids: Collection[str], now: str) -> None:
        """Mark these Books (each with a Book File in a Read Folder) Finished, as seeded,
        unless one has a mark already, Finished or cleared: seeding never overrides the
        reader. Call it inside a write, holding the lock."""
        self._db.executemany(
            "INSERT OR IGNORE INTO finished_marks (book_id, state, marked_by, marked_at)"
            " VALUES (?, 'finished', 'seeding', ?)",
            [(book_id, now) for book_id in sorted(book_ids)],
        )

    def books_with_files(self) -> list[StoredBook]:
        return self._books_with_files("")

    def book(self, book_id: str) -> StoredBook | None:
        found = self._books_with_files("WHERE f.book_id = ?", (book_id,))
        return found[0] if found else None

    def record_inspection(self, book_id: str, page_count: int | None) -> None:
        """Record what was read from inside the Book; no page count means unreadable."""
        with self._lock, self._db:
            self._db.execute(
                "UPDATE books SET inspected = 1, page_count = ?, unreadable = ? WHERE book_id = ?",
                (page_count, page_count is None, book_id),
            )

    def _books_with_files(self, where: str, parameters: tuple = ()) -> list[StoredBook]:
        with self._lock:
            rows = self._db.execute(
                "SELECT f.book_id, f.rel_path, f.category, f.mtime_ns, b.inspected, b.page_count, b.unreadable,"
                " coalesce(p.started, 0), coalesce(m.state = 'finished', 0)"
                " FROM book_files f JOIN books b USING (book_id)"
                " LEFT JOIN reading_positions p USING (book_id)"
                " LEFT JOIN finished_marks m USING (book_id) "
                + where
                + " ORDER BY f.book_id, f.rel_path COLLATE NOCASE",
                parameters,
            ).fetchall()
        grouped: dict[str, tuple[list[str], set[str], tuple]] = {}
        modified: dict[str, int] = {}
        for book_id, rel_path, category, mtime_ns, *details in rows:
            paths, categories, _ = grouped.setdefault(book_id, ([], set(), tuple(details)))
            paths.append(rel_path)
            categories.add(category)
            modified[book_id] = max(modified.get(book_id, mtime_ns), mtime_ns)
        return [
            StoredBook(
                book_id=book_id,
                rel_paths=tuple(paths),
                categories=tuple(sorted(categories)),
                inspected=bool(inspected),
                page_count=page_count,
                unreadable=bool(unreadable),
                started=bool(started),
                finished=bool(finished),
                modified_ns=modified[book_id],
            )
            for book_id, (paths, categories, (inspected, page_count, unreadable, started, finished)) in grouped.items()
        ]

    def save_position(self, book_id: str, position: StoredPosition, moved: bool = True) -> None:
        """Save, unless the same writer has already saved a later one: two saves can
        arrive out of order (a throttled save, then the flush as the window closes).
        A save that didn't move (`moved` false) keeps the place already saved, which may
        be another device's, and only says when the Book was last read.
        Started is sticky, and set by any save that says so, late or not."""
        update = PLACE_UPDATE if moved else "last_read_at = excluded.last_read_at"
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO reading_positions (book_id, format, locator_type, locator_value,"
                " zoom, scroll_ratio, last_read_at, writer, sequence, started)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
                f" ON CONFLICT (book_id) DO UPDATE SET {update}",
                (
                    book_id,
                    position.format,
                    position.locator_type,
                    position.locator_value,
                    position.zoom,
                    position.scroll_ratio,
                    position.last_read_at,
                    position.writer,
                    position.sequence,
                    position.started,
                ),
            )
            if position.started:
                self._db.execute("UPDATE reading_positions SET started = 1 WHERE book_id = ?", (book_id,))

    def save_current_position(
        self, book_id: str, position_at: Callable[[str | None], StoredPosition], moved: bool
    ) -> None:
        """Save to the Book that stands for this one now (see current_book_id), in one
        step with finding it, so a scan's carry-over can't land in between and leave the
        save on a Missing Book. `position_at` makes the position, given when that Book's
        Reader Tab was opened, if it is open."""
        with self._lock:
            book_id = self.current_book_id(book_id)
            self.save_position(book_id, position_at(self.tab_joined_at(book_id)), moved)

    def position(self, book_id: str) -> StoredPosition | None:
        with self._lock:
            row = self._db.execute(
                "SELECT format, locator_type, locator_value, zoom, scroll_ratio, last_read_at,"
                " writer, sequence, started FROM reading_positions WHERE book_id = ?",
                (book_id,),
            ).fetchone()
        return StoredPosition(*row[:-1], started=bool(row[-1])) if row else None

    def carry_position_over(self, from_book_id: str, to_book_id: str, page_count: int | None, writer: str) -> bool:
        """Give the second Book the first one's page (within its `page_count`), from the
        top, at the zoom "auto", as started: in one step with checking that the second
        hasn't been started, so a save landing in between can't be overwritten. Only a
        page Locator carries over. Whether it was carried over."""
        with self._lock:
            place, kept = self.position(from_book_id), self.position(to_book_id)
            if place is None or place.locator_type != "page" or (kept is not None and kept.started):
                return False
            page = int(place.locator_value)
            if page_count:
                page = min(page, page_count)
            carried = dataclasses.replace(
                place, locator_value=str(page), zoom="auto", scroll_ratio=0.0, writer=writer, sequence=0, started=True
            )
            self.save_position(to_book_id, carried)
            return True

    def mark_current_finished(self, book_id: str, finished: bool, now: str) -> ReadingStatus:
        """Mark the Book that stands for this one now (see current_book_id) Finished, or
        clear its mark, by the reader's own hand: in one step with finding it, so a scan's
        carry-over can't land in between and leave the mark on a Missing Book. Marking it
        the same way again changes nothing, not even when it was marked. Its Reading
        Position, and whether it was started, are left as they were. Returns its Reading
        Status now."""
        with self._lock, self._db:
            book_id = self.current_book_id(book_id)
            self._db.execute(
                "INSERT INTO finished_marks (book_id, state, marked_by, marked_at) VALUES (?, ?, 'reader', ?)"
                " ON CONFLICT (book_id) DO UPDATE SET"
                " state = excluded.state, marked_by = excluded.marked_by, marked_at = excluded.marked_at"
                " WHERE finished_marks.state != excluded.state",
                (book_id, "finished" if finished else "cleared", now),
            )
            return self.current_reading_status(book_id)

    def current_reading_status(self, book_id: str) -> ReadingStatus:
        """The Reading Status of the Book that stands for this one now (see current_book_id)."""
        with self._lock:
            book_id = self.current_book_id(book_id)
            finished = self._db.execute(
                "SELECT 1 FROM finished_marks WHERE book_id = ? AND state = 'finished'", (book_id,)
            ).fetchone()
            started = self._db.execute(
                "SELECT 1 FROM reading_positions WHERE book_id = ? AND started = 1", (book_id,)
            ).fetchone()
        return reading_status(bool(finished), bool(started))

    def add_bookmark(self, book_id: str, bookmark: StoredBookmark) -> StoredBookmark:
        """Bookmark a page of the Book that stands for this one now (see current_book_id),
        in one step with finding it, as a Reading Position save does."""
        with self._lock, self._db:
            book_id = self.current_book_id(book_id)
            bookmark_id = self._db.execute(
                f"INSERT INTO bookmarks (book_id, {BOOKMARK_FIELDS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    book_id,
                    bookmark.format,
                    bookmark.locator_type,
                    bookmark.locator_value,
                    bookmark.label,
                    bookmark.note,
                    bookmark.created_at,
                    bookmark.updated_at,
                ),
            ).lastrowid
        return dataclasses.replace(bookmark, bookmark_id=bookmark_id)

    def edit_bookmark(
        self, book_id: str, bookmark_id: int, apply_edit: Callable[[StoredBookmark], StoredBookmark]
    ) -> StoredBookmark | None:
        """Change the label and Note of a Bookmark of the Book that stands for this one now,
        as `apply_edit` makes them from the stored Bookmark; its Locator stays. None: the
        Book has no such Bookmark."""
        with self._lock, self._db:
            book_id = self.current_book_id(book_id)
            stored = self._bookmark(book_id, bookmark_id)
            if stored is None:
                return None
            edited = apply_edit(stored)
            self._db.execute(
                "UPDATE bookmarks SET label = ?, note = ?, updated_at = ? WHERE bookmark_id = ?",
                (edited.label, edited.note, edited.updated_at, bookmark_id),
            )
            return dataclasses.replace(stored, label=edited.label, note=edited.note, updated_at=edited.updated_at)

    def delete_bookmark(self, book_id: str, bookmark_id: int) -> bool:
        """Delete a Bookmark of the Book that stands for this one now; False if it has none
        such."""
        if not 0 < bookmark_id <= MAX_ROW_ID:
            return False
        with self._lock, self._db:
            book_id = self.current_book_id(book_id)
            deleted = self._db.execute(
                "DELETE FROM bookmarks WHERE book_id = ? AND bookmark_id = ?", (book_id, bookmark_id)
            )
            return deleted.rowcount > 0

    def bookmarks(self, book_id: str) -> list[StoredBookmark]:
        """The Bookmarks of the Book that stands for this one now, by page, then in the
        order they were made."""
        with self._lock:
            book_id = self.current_book_id(book_id)
            rows = self._db.execute(
                f"SELECT {BOOKMARK_COLUMNS}"
                " FROM bookmarks WHERE book_id = ?"
                " ORDER BY CASE locator_type WHEN 'page' THEN CAST(locator_value AS INTEGER) END,"
                " created_at, bookmark_id",
                (book_id,),
            ).fetchall()
        return [StoredBookmark(*row) for row in rows]

    def _bookmark(self, book_id: str, bookmark_id: int) -> StoredBookmark | None:
        if not 0 < bookmark_id <= MAX_ROW_ID:
            return None
        row = self._db.execute(
            f"SELECT {BOOKMARK_COLUMNS} FROM bookmarks WHERE book_id = ? AND bookmark_id = ?",
            (book_id, bookmark_id),
        ).fetchone()
        return StoredBookmark(*row) if row else None

    def started_books(self, limit: int) -> list[str]:
        """Started Books that are on the Shelf (they have a Book File) and not Finished,
        most recently read first. Last-read times are ISO 8601 UTC in one format, so they
        sort as text."""
        with self._lock:
            rows = self._db.execute(
                "SELECT book_id FROM reading_positions"
                " WHERE started = 1 AND book_id IN (SELECT book_id FROM book_files)"
                " AND book_id NOT IN (SELECT book_id FROM finished_marks WHERE state = 'finished')"
                " ORDER BY last_read_at DESC, book_id LIMIT ?",
                (limit,),
            ).fetchall()
        return [book_id for (book_id,) in rows]

    def restart_tab_minutes(self, now: str) -> None:
        """At launch, every Reader Tab counts as opened now: time the app wasn't running
        doesn't count towards a Book being started."""
        with self._lock, self._db:
            self._db.execute("UPDATE reader_tabs SET joined_at = ?", (now,))

    def tab_joined_at(self, book_id: str) -> str | None:
        """When the Book's Reader Tab was opened, if it is open."""
        with self._lock:
            row = self._db.execute("SELECT joined_at FROM reader_tabs WHERE book_id = ?", (book_id,)).fetchone()
        return row[0] if row else None

    def reader_tabs(self) -> ReaderTabs:
        with self._lock:
            book_ids = self._db.execute("SELECT book_id FROM reader_tabs ORDER BY tab_order").fetchall()
            active = self._db.execute("SELECT active_book_id FROM reader_tab_set").fetchone()
        return ReaderTabs(tuple(book_id for (book_id,) in book_ids), active[0] if active else None)

    def replace_reader_tabs(self, tabs: ReaderTabs, writer: str, sequence: int, now: str) -> None:
        """Replace the whole tab set, unless the same writer has already saved a later one
        (see save_position). A Book already open keeps the time its tab was opened.

        Each Book is first resolved to the one that stands for it now (a page may still
        show a Book whose file was replaced), in the same step, so a scan's carry-over
        can't land in between."""
        with self._lock:
            current = [self.current_book_id(book_id) for book_id in tabs.book_ids]
            tabs = ReaderTabs(
                tuple(dict.fromkeys(current)), self.current_book_id(tabs.active) if tabs.active else None
            )
            self._replace_reader_tabs(tabs, writer, sequence, now)

    def _replace_reader_tabs(self, tabs: ReaderTabs, writer: str, sequence: int, now: str) -> None:
        with self._lock, self._db:
            newer = self._db.execute(
                "SELECT 1 FROM reader_tab_set WHERE writer = ? AND sequence >= ?", (writer, sequence)
            ).fetchone()
            if newer:
                return
            joined = dict(self._db.execute("SELECT book_id, joined_at FROM reader_tabs").fetchall())
            self._db.execute("DELETE FROM reader_tabs")
            self._db.executemany(
                "INSERT INTO reader_tabs (tab_order, book_id, joined_at) VALUES (?, ?, ?)",
                [
                    (order, book_id, joined[book_id] if book_id in joined else now)
                    for order, book_id in enumerate(tabs.book_ids)
                ],
            )
            self._db.execute(
                "INSERT OR REPLACE INTO reader_tab_set (id, active_book_id, writer, sequence)"
                " VALUES (1, ?, ?, ?)",
                (tabs.active, writer, sequence),
            )

    def current_book_id(self, book_id: str) -> str:
        """The Book that stands for this one now: itself, unless it has no Book File and
        its place was carried over to another Book (followed through any later
        replacements). A save sent for a Book just before its file was replaced then
        reaches the Book that replaced it."""
        seen = set()
        with self._lock:
            while book_id not in seen:
                seen.add(book_id)
                if self._db.execute("SELECT 1 FROM book_files WHERE book_id = ? LIMIT 1", (book_id,)).fetchone():
                    return book_id
                row = self._db.execute(
                    "SELECT new_book_id FROM carried_over WHERE old_book_id = ?", (book_id,)
                ).fetchone()
                if row is None:
                    return book_id
                book_id = row[0]
        return book_id

    def is_known(self, book_id: str) -> bool:
        """A Book the Reader State knows: on the Shelf, or Missing."""
        return bool(self.known_book_ids([book_id]))

    def known_book_ids(self, book_ids: list[str]) -> set[str]:
        """Which of these are Books the Reader State knows, Missing Books included."""
        with self._lock:
            rows = self._db.execute(
                f"SELECT book_id FROM books WHERE book_id IN ({', '.join('?' * len(book_ids))})",
                book_ids,
            ).fetchall()
        return {book_id for (book_id,) in rows}

    def rel_paths_of(self, book_id: str) -> list[str]:
        with self._lock:
            rows = self._db.execute(
                "SELECT rel_path FROM book_files WHERE book_id = ? ORDER BY rel_path COLLATE NOCASE",
                (book_id,),
            ).fetchall()
        return [rel_path for (rel_path,) in rows]

    def record_move_out(self, book_id: str, folder: str, files: list[MovedFile], moved_at: str) -> MoveRecord:
        """Record that these Book Files of the Book have moved out of the Library, in one
        step with taking them off the Shelf. If that leaves the Book Missing, its Reader
        Tab closes. Its Reading Position is kept."""
        with self._lock, self._db:
            action_id = self._db.execute(
                "INSERT INTO move_actions (book_id, folder, moved_at) VALUES (?, ?, ?)", (book_id, folder, moved_at)
            ).lastrowid
            self._db.executemany(
                "INSERT INTO moved_files (action_id, from_rel_path, to_rel_path, size, mtime_ns)"
                " VALUES (?, ?, ?, ?, ?)",
                [(action_id, f.source, f.target, f.size, f.mtime_ns) for f in files],
            )
            self._db.executemany("DELETE FROM book_files WHERE rel_path = ?", [(f.source,) for f in files])
            if not self._db.execute("SELECT 1 FROM book_files WHERE book_id = ? LIMIT 1", (book_id,)).fetchone():
                self._db.execute("DELETE FROM reader_tabs WHERE book_id = ?", (book_id,))
                self._db.execute(
                    "UPDATE reader_tab_set SET active_book_id = NULL WHERE active_book_id = ?", (book_id,)
                )
        return MoveRecord(action_id, book_id, folder, moved_at, tuple(files))

    def record_move_back(
        self, action_id: int, files: list[BookFileRecord], seed_finished: Collection[str], now: str
    ) -> None:
        """The move is undone: its Book Files are back on the Shelf, and it is forgotten.
        A Book now back in a Read Folder, in `seed_finished`, is seeded as a Scan would
        (see _seed_finished), in the same step, as no Scan runs."""
        with self._lock, self._db:
            self._db.executemany(
                "INSERT OR REPLACE INTO book_files (rel_path, book_id, size, mtime_ns, category)"
                " VALUES (?, ?, ?, ?, ?)",
                [(f.rel_path, f.book_id, f.size, f.mtime_ns, f.category) for f in files],
            )
            self._db.execute("DELETE FROM move_actions WHERE action_id = ?", (action_id,))
            self._seed_finished(seed_finished, now)

    def move_records(self) -> list[MoveRecord]:
        """Every recorded move not undone, newest first."""
        with self._lock:
            actions = self._db.execute(
                "SELECT action_id, book_id, folder, moved_at FROM move_actions ORDER BY action_id DESC"
            ).fetchall()
            files = self._db.execute(
                "SELECT action_id, from_rel_path, to_rel_path, size, mtime_ns FROM moved_files ORDER BY rowid"
            ).fetchall()
        by_action: dict[int, list[MovedFile]] = {}
        for action_id, *file in files:
            by_action.setdefault(action_id, []).append(MovedFile(*file))
        return [MoveRecord(*action, tuple(by_action.get(action[0], []))) for action in actions]

    def _migrate(self) -> None:
        with self._lock:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
            for target, script in enumerate(MIGRATIONS[version:], start=version + 1):
                self._db.executescript(f"BEGIN; {script} PRAGMA user_version = {target}; COMMIT;")
