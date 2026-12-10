"""The server's lifeline to its UI: it stops itself once the UI has gone quiet.

The UI sends a heartbeat about every 15 s. If none arrives for 60 s, the window was
closed, crashed or killed without the launcher noticing (ADR 0003), so the server stops.
Starting to watch counts as a heartbeat, so a UI that never opens doesn't keep the server
running.

Silence is measured on its own clock, in seconds (monotonic, so changes to the time of
day don't count), injectable for tests. A machine waking from sleep must not look like
a minute of silence: when this watch itself was held up for a while, the UI gets a
fresh minute to be heard from.
"""

import logging
import threading
import time
from collections.abc import Callable

SILENCE_LIMIT = 60.0  # seconds
CHECK_EVERY = 1.0  # seconds between looks
HELD_UP_AFTER = 10.0  # seconds between looks that mean the machine slept, or we were paused

log = logging.getLogger(__name__)


class Heartbeat:
    def __init__(self, on_silence: Callable[[], None], clock: Callable[[], float] = time.monotonic):
        self._clock = clock
        self._on_silence = on_silence
        self._lock = threading.Lock()
        self._last = clock()
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._watch, name="heartbeat", daemon=True)

    def start(self) -> None:
        with self._lock:
            self._last = self._clock()  # the minute starts now, however long startup took
        self._thread.start()

    def beat(self) -> None:
        with self._lock:
            self._last = self._clock()

    def stop(self) -> None:
        self._done.set()

    def _watch(self) -> None:
        looked = time.monotonic()
        while not self._done.wait(CHECK_EVERY):
            looked_before, looked = looked, time.monotonic()
            with self._lock:
                if looked - looked_before > HELD_UP_AFTER:
                    self._last = self._clock()
                silent_for = self._clock() - self._last
            if silent_for > SILENCE_LIMIT:
                log.info("No heartbeat from the UI for %d s: stopping", silent_for)
                self._on_silence()
                return
