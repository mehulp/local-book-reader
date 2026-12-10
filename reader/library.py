"""The Library as the server holds it: its Reader State, Covers and Scans, opened once the
Library Root can be reached.

The server starts whether or not the Library drive is there. Until it is, nothing is
opened and no Reader State is created anywhere: the Reader State lives only inside the
Library Root (ADR 0002). Each request that needs the Library tries again, so plugging
the drive in and pressing Retry loads the Shelf without a restart.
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

log = logging.getLogger(__name__)


class LibraryUnavailable(Exception):
    """The Library Root can't be reached: the drive isn't plugged in, or not mounted yet."""


class Library:
    def __init__(self, config: Config, clock: Callable[[], datetime]):
        self._config = config
        self._clock = clock
        self._lock = threading.Lock()
        self._opened: tuple[ReaderStateStore, Covers, Scans] | None = None
        self._closed = False

    def open(self) -> bool:
        """Open the Library if it isn't yet and its root can be reached; whether it's open.
        On opening, every Reader Tab counts as opened now, and a Scan starts."""
        with self._lock:
            if self._opened is not None:
                return True
            if self._closed or not self._config.library_root.is_dir():
                return False
            try:
                store = ReaderStateStore(self._config.reader_state_dir / "reader.db")
                covers = Covers(self._config.reader_state_dir / "covers")
            except (OSError, sqlite3.Error) as error:
                # e.g. the drive went away just now, or is read-only
                log.warning("Couldn't open the Library at %s: %s", self._config.library_root, error)
                return False
            store.restart_tab_minutes(positions.timestamp(self._clock()))
            scans = Scans(lambda progress: scan(self._config, store, covers, progress))
            self._opened = (store, covers, scans)
            log.info("Opened the Library at %s", self._config.library_root)
        scans.start()  # in the background: the Shelf is served at once from what's known
        return True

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
            store, _, scans = opened
            scans.stop()
            store.close()

    def _parts(self) -> tuple[ReaderStateStore, Covers, Scans]:
        self.open()
        opened = self._opened
        if opened is None:  # can't be reached, or the server is shutting down
            raise LibraryUnavailable(str(self._config.library_root))
        return opened
