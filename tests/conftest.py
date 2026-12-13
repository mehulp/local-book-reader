import dataclasses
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
from reader.config import DEFAULT_PORT, AllowedHost, Config
from tests.dictionary import SampleDictionary
from tests.library import SampleLibrary


LOCAL = f"http://127.0.0.1:{DEFAULT_PORT}"  # the reader answers only to its local names, at its port


@pytest.fixture
def library(tmp_path: Path) -> SampleLibrary:
    return SampleLibrary(tmp_path / "Pdf books")


@pytest.fixture
def other_library(tmp_path: Path) -> SampleLibrary:
    """A second Library, on another drive, that the reader hasn't opened."""
    library = SampleLibrary(tmp_path / "F drive" / "Pdf books")
    library.pdf("Fiction/Kim.pdf")
    return library


@pytest.fixture
def dictionary(tmp_path: Path) -> SampleDictionary:
    """A sample Dictionary, written once a word is described. Give `dictionary.path` to
    start_app or serve."""
    return SampleDictionary(tmp_path / "Dictionary" / "dictionary.sqlite")


@pytest.fixture
def no_dictionary(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Where no Dictionary is: what the app is given unless a test gives it one, so no test
    finds the developer's own built from WordNet."""
    return tmp_path_factory.mktemp("no Dictionary") / "dictionary.sqlite"


@pytest.fixture
def config(library: SampleLibrary) -> Config:
    return Config(library_root=library.root)


@pytest.fixture
def config_file(tmp_path_factory: pytest.TempPathFactory, config: Config) -> Path:
    """The settings file the app is told it was started from, saying what `config` does.
    (Not in tmp_path, which some tests need to see left empty.)"""
    path = tmp_path_factory.mktemp("LocalBookReader") / "config.toml"
    folders = ", ".join(f"'{folder}'" for folder in config.excluded_folders)
    path.write_text(
        f"library_root = '{config.library_root}'\nexcluded_folders = [{folders}]\nport = {config.port}\n",
        encoding="utf-8",
    )
    return path


class FakeFolderPicker:
    """The native folder picker in tests: answers with `chosen` (None: cancelled)."""

    def __init__(self) -> None:
        self.chosen: Path | None = None
        self.opened = 0

    def choose_folder(self) -> Path | None:
        self.opened += 1
        return self.chosen


@pytest.fixture
def folder_picker() -> FakeFolderPicker:
    return FakeFolderPicker()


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
def start_app(config: Config, config_file: Path, no_dictionary: Path) -> Iterator[Callable[..., TestClient]]:
    """Start the app in process against the sample Library, as if from `config_file`.
    Build the Library first: a scan starts when the app starts, and by default this waits
    for it to finish."""
    clients: list[TestClient] = []

    def start(
        clock: "FakeClock | None" = None,
        wait_for_scan: bool = True,
        folder_picker: "FakeFolderPicker | None" = None,
        stop: Callable[[], None] | None = None,
        heartbeat_clock: "FakeTimer | None" = None,
        background: bool = False,
        allowed_hosts: tuple[str, ...] = (),
        dictionary: Path | None = None,
    ) -> TestClient:
        """`stop` stands in for the server's way of stopping itself; given it, the app
        watches for heartbeats (on `heartbeat_clock`), unless it's in `background` mode.
        `allowed_hosts` are the extra names it answers to, as in `config.toml`.
        `dictionary` is the Dictionary file; without it, there's none."""
        options = {name: value for name, value in [("clock", clock), ("heartbeat_clock", heartbeat_clock)] if value}
        app = create_app(
            dataclasses.replace(config, allowed_hosts=tuple(map(AllowedHost.parse, allowed_hosts))),
            config_path=config_file, folder_picker=folder_picker, stop=stop, background=background,
            dictionary_path=dictionary or no_dictionary, **options
        )
        client = TestClient(app, base_url=LOCAL)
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
