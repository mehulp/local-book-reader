import os
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reader import scanner
from reader.app import create_app
from reader.config import Config
from tests.library import SampleLibrary


LOCAL = "http://127.0.0.1"  # the reader answers only to its local names


@pytest.fixture
def library(tmp_path: Path) -> SampleLibrary:
    return SampleLibrary(tmp_path / "Pdf books")


@pytest.fixture
def config(library: SampleLibrary) -> Config:
    return Config(library_root=library.root)


class FakeClock:
    """The app's clock in tests: time moves only when the test says so."""

    def __init__(self) -> None:
        self.now = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


class FakeTimer:
    """The heartbeat's clock in tests: seconds that pass only when the test says so."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def start_app(config: Config) -> Iterator[Callable[..., TestClient]]:
    """Start the app in process against the sample Library. Build the Library first:
    a scan starts when the app starts, and by default this waits for it to finish."""
    clients: list[TestClient] = []

    def start(clock: "FakeClock | None" = None, wait_for_scan: bool = True) -> TestClient:
        client = TestClient(create_app(config, clock=clock) if clock else create_app(config), base_url=LOCAL)
        client.__enter__()
        clients.append(client)
        if wait_for_scan:
            scan_finished(client)
        return client

    yield start
    for client in clients:
        client.__exit__(None, None, None)


def scan_finished(client: TestClient) -> dict:
    """Wait until no scan is running, and return the scan status."""
    deadline = time.monotonic() + 15
    while (status := client.get("/api/scan-status").json())["running"]:
        if time.monotonic() > deadline:
            pytest.fail(f"The scan didn't finish: {status}")
        time.sleep(0.02)
    return status


def rescan(client: TestClient) -> dict:
    """Rescan and wait for it to finish."""
    assert client.post("/api/rescan").status_code == 202
    return scan_finished(client)


class HeldFingerprints:
    """Fingerprinting any file in `paths` waits until `release()`, so a test can look at
    the app while a scan is part-way through, as when it meets a large file on a slow
    drive."""

    def __init__(self) -> None:
        self.paths: set[Path] = set()
        self.reached = threading.Event()
        self.released = threading.Event()

    def wait_until_reached(self) -> None:
        assert self.reached.wait(10), "The scan never reached a held file"

    def release(self) -> None:
        self.released.set()


@pytest.fixture
def held_fingerprints(monkeypatch) -> Iterator[HeldFingerprints]:
    held = HeldFingerprints()
    book_id = scanner.book_id

    def fingerprint(path: Path) -> str:
        if path in held.paths:
            held.reached.set()
            held.released.wait(15)  # never hangs the app's shutdown for good
        return book_id(path)

    monkeypatch.setattr(scanner, "book_id", fingerprint)
    yield held
    held.release()


@pytest.fixture
def growing_while_fingerprinted(monkeypatch) -> set[Path]:
    """PDFs added to this set grow just as the scan fingerprints them, as a download still
    being written does."""
    growing: set[Path] = set()
    book_id = scanner.book_id

    def fingerprint(path: Path) -> str:
        if path in growing:
            with path.open("ab") as handle:
                handle.write(b"\n% more of the download")
        return book_id(path)

    monkeypatch.setattr(scanner, "book_id", fingerprint)
    return growing


@pytest.fixture
def locked_when_inspected(monkeypatch) -> set[Path]:
    """PDFs added to this set are found by the scan but can't be opened by the time
    they're inspected, as when Windows has a file locked mid-download or mid-sync."""
    if os.geteuid() == 0:
        pytest.skip("root ignores file permissions")
    locked: set[Path] = set()
    inspect_pdf = scanner.inspect_pdf

    def inspect_while_locked(path: Path):
        if path not in locked:
            return inspect_pdf(path)
        path.chmod(0)
        try:
            return inspect_pdf(path)
        finally:
            path.chmod(0o644)

    monkeypatch.setattr(scanner, "inspect_pdf", inspect_while_locked)
    return locked
