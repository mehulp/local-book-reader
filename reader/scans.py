"""Running scans in the background: at most one at a time, with progress others can read.

Launch starts a scan and serves at once from what the Reader State already knows; a
Rescan asked for while one runs starts nothing. A scan stops early, writing nothing
more, when the app shuts down.
"""

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager

log = logging.getLogger(__name__)

STOP_WAIT = 3  # seconds to wait for a scan to give up when the app shuts down


class ScanStopped(Exception):
    """The app is shutting down: the scan gives up where it is."""


class Progress:
    """What a running scan is doing. The scan reports through it; any thread may read
    it. The stages, in order: finding (listing the Library's PDFs, total unknown),
    checking (each file's Book ID), reading (page counts and Covers of new Books)."""

    def __init__(self, stop: threading.Event, on_shelf_changed: Callable[[], None]):
        self._lock = threading.Lock()
        self._stop = stop
        self._on_shelf_changed = on_shelf_changed
        self._stage: str | None = None
        self._done = 0
        self._total: int | None = None
        self.added_titles: list[str] = []  # the Books this scan added to the Reader State (#65)

    def added(self, titles: list[str]) -> None:
        with self._lock:
            self.added_titles = titles

    def begin(self, stage: str, total: int | None = None) -> None:
        self._raise_if_stopping()
        with self._lock:
            self._stage, self._done, self._total = stage, 0, total

    def advance(self) -> None:
        """One more file or Book done. Raises ScanStopped if the app is shutting down."""
        self._raise_if_stopping()
        with self._lock:
            self._done += 1

    def shelf_changed(self) -> None:
        self._on_shelf_changed()

    def snapshot(self) -> dict:
        with self._lock:
            return {"stage": self._stage, "done": self._done, "total": self._total}

    def _raise_if_stopping(self) -> None:
        if self._stop.is_set():
            raise ScanStopped


class Scans:
    """Starts scans, one at a time, each in its own thread."""

    def __init__(self, scan: Callable[[Progress], None]):
        self._scan = scan
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._progress: Progress | None = None
        self._shelf_version = 0
        self._finished = 0  # scans finished, and with them the last one's report (#65)
        self._added: list[str] = []
        self._paused = False  # Book Files are being moved (reader.moves)

    def start(self) -> bool:
        """Start a scan, unless one is running already (or the app is shutting down).
        Returns whether this started one."""
        with self._lock:
            if self._progress is not None or self._paused or self._stop.is_set():
                return False
            self._progress = Progress(self._stop, self._shelf_changed)
            self._thread = threading.Thread(target=self._run, args=(self._progress,), name="scan", daemon=True)
            self._thread.start()
            return True

    def status(self) -> dict:
        """Whether a scan is running, its stage and progress, and the Shelf's version: a
        number that changes whenever a scan may have changed what the Shelf shows."""
        with self._lock:
            progress, shelf_version = self._progress, self._shelf_version
            last_scan = {"id": self._finished, "added": list(self._added)}
        idle = {"stage": None, "done": 0, "total": None}
        return {
            "running": progress is not None,
            **(progress.snapshot() if progress else idle),
            "shelf_version": shelf_version,
            # The Books the latest finished scan added, by Title, numbered so a viewer can
            # tell a scan it hasn't heard of from one it has.
            "last_scan": last_scan,
        }

    @contextmanager
    def paused(self) -> Iterator[bool]:
        """While held, no scan starts. Yields False, holding nothing, if one is running
        (or the app is shutting down): then the caller should not go ahead."""
        with self._lock:
            if self._progress is not None or self._stop.is_set():
                yield False
                return
            self._paused = True
        try:
            yield True
        finally:
            with self._lock:
                self._paused = False

    def stop(self) -> None:
        """Ask a running scan to give up, and start no more. A scan gives up between files,
        so one in the middle of a slow read (a large PDF, a drive waking up) may not have
        by the time this stops waiting for it. It runs in a daemon thread, and writes
        nothing that would leave the Reader State half done, so the app can still exit."""
        with self._lock:
            self._stop.set()
            thread = self._thread
        if thread is not None:
            thread.join(STOP_WAIT)

    def _run(self, progress: Progress) -> None:
        completed = False
        try:
            self._scan(progress)
            completed = True
        except ScanStopped:
            log.info("Scan stopped: the app is shutting down")
        except Exception:
            if self._stop.is_set():  # e.g. the Reader State was closed under a slow read
                log.info("Scan stopped: the app is shutting down")
            else:
                log.exception("Scan failed")  # the next Rescan or launch tries again
        finally:
            with self._lock:
                self._progress = None
                self._shelf_version += 1
                if completed:  # one that stopped or failed reports nothing: the Shelf still shows its Books
                    self._finished += 1
                    self._added = progress.added_titles

    def _shelf_changed(self) -> None:
        with self._lock:
            self._shelf_version += 1
