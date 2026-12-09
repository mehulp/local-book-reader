import os
from datetime import UTC, datetime, timedelta
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reader import scanner
from reader.app import create_app
from reader.config import Config
from tests.library import SampleLibrary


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


@pytest.fixture
def start_app(config: Config) -> Iterator[Callable[[], TestClient]]:
    """Start the app in process against the sample Library. Build the Library first:
    the scan runs when the app starts."""
    clients: list[TestClient] = []

    def start(clock: "FakeClock | None" = None) -> TestClient:
        client = TestClient(create_app(config, clock=clock) if clock else create_app(config))
        client.__enter__()
        clients.append(client)
        return client

    yield start
    for client in clients:
        client.__exit__(None, None, None)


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
