"""The Library as the server holds it: its Reader State, Covers and Scans, opened once the
Library Root can be reached.

The server starts whether or not the Library drive is there. Until it is, nothing is
opened and no Reader State is created anywhere: the Reader State lives only inside the
Library Root (ADR 0002). Every use checks again, so plugging the drive in and pressing
Retry loads the Shelf without a restart; and a drive unplugged while open is noticed,
and the Library closed, so Retry can open it afresh once it's back.
"""

import logging
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime

from reader import positions
from reader.config import Config
from reader.covers import Covers
from reader.scanner import scan
from reader.scans import Scans
from reader.store import ReaderStateStore

# Why the Library isn't open.
NOT_FOUND = "not_found"  # its root can't be reached: the drive isn't plugged in
CANT_OPEN = "cant_open"  # its root is there, but its Reader State can't be opened
STOPPING = "stopping"  # the server is shutting down

log = logging.getLogger(__name__)


class LibraryUnavailable(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class Library:
    def __init__(self, config: Config, clock: Callable[[], datetime]):
        self._config = config
        self._clock = clock
        self._lock = threading.Lock()
        self._opened: tuple[ReaderStateStore, Covers, Scans] | None = None
        self._closed = False

    def check(self) -> str | None:
        """Open the Library if it isn't open and can be, or close it if its drive has gone.
        None once it's open; otherwise why it isn't (NOT_FOUND, CANT_OPEN or STOPPING).
        On opening, every Reader Tab counts as opened now, and a Scan starts."""
        gone = None
        with self._lock:
            if self._closed:
                return STOPPING
            if not self._config.library_root.is_dir():
                gone, self._opened = self._opened, None
                reason = NOT_FOUND
            elif self._opened is not None:
                return None
            else:
                self._opened = self._open()
                reason = None if self._opened else CANT_OPEN
                opened = self._opened
        if gone is not None:
            log.warning("The Library drive has gone: %s", self._config.library_root)
            _close(gone)
            return reason
        if reason is None:
            opened[2].start()  # a Scan, in the background: the Shelf is served at once
        return reason

    def _open(self) -> tuple[ReaderStateStore, Covers, Scans] | None:
        store = None
        try:
            store = ReaderStateStore(self._config.reader_state_dir / "reader.db")
            covers = Covers(self._config.reader_state_dir / "covers")
            store.restart_tab_minutes(positions.timestamp(self._clock()))
        except (OSError, sqlite3.Error) as error:
            # e.g. a read-only or full drive, or the drive went away just now
            log.warning("Couldn't open the Library at %s: %s", self._config.library_root, error)
            if store is not None:
                store.close()
            return None
        log.info("Opened the Library at %s", self._config.library_root)
        return store, covers, Scans(lambda progress: scan(self._config, store, covers, progress, self._clock))

    @property
    def store(self) -> ReaderStateStore:
        return self._parts()[0]

    @property
    def covers(self) -> Covers:
        return self._parts()[1]

    @property
    def scans(self) -> Scans:
        return self._parts()[2]

    def close(self) -> None:
        """Stop any Scan and close the Reader State. Nothing opens after this."""
        with self._lock:
            opened, self._opened, self._closed = self._opened, None, True
        if opened is not None:
            _close(opened)

    def _parts(self) -> tuple[ReaderStateStore, Covers, Scans]:
        reason = self.check()
        opened = self._opened
        if reason is not None or opened is None:  # closed just now, by another thread
            raise LibraryUnavailable(reason or NOT_FOUND)
        return opened


def _close(opened: tuple[ReaderStateStore, Covers, Scans]) -> None:
    store, _, scans = opened
    scans.stop()
    try:
        store.close()
    except sqlite3.Error as error:  # its drive may be gone
        log.warning("Couldn't close the Reader State cleanly: %s", error)
