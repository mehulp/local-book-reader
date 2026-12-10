"""The Library drive may not be plugged in when the server starts: the server still
starts, creates nothing anywhere, and opens the Library once the drive is there."""

from pathlib import Path

import pytest

from reader.config import Config
from tests.conftest import scan_finished
from tests.library import SampleLibrary


@pytest.fixture
def missing_root(tmp_path) -> Path:
    return tmp_path / "E drive" / "Pdf books"  # the drive isn't plugged in


@pytest.fixture
def config(missing_root) -> Config:
    return Config(library_root=missing_root)


def test_without_its_drive_the_library_is_unavailable_and_nothing_is_created(missing_root, start_app, tmp_path):
    client = start_app(wait_for_scan=False)

    assert client.get("/api/library").json() == {"available": False, "library_root": str(missing_root)}
    assert client.get("/api/health").status_code == 200  # the server itself is up
    for route in ["/api/books", "/api/categories", "/api/scan-status", "/api/continue-reading", "/api/reader-tabs"]:
        response = client.get(route)
        assert (route, response.status_code, response.json()) == (route, 503, {"detail": "Library drive not found"})
    assert list(tmp_path.rglob("*")) == []  # no Reader State, nor any folder, anywhere


def test_once_the_drive_is_there_the_library_opens_without_a_restart(missing_root, start_app):
    client = start_app(wait_for_scan=False)
    assert client.get("/api/library").json()["available"] is False

    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf")  # the drive is plugged in

    assert client.get("/api/library").json()["available"] is True
    assert (missing_root / ".reader_state" / "reader.db").is_file()
    scan_finished(client)
    assert [book["title"] for book in client.get("/api/books").json()["books"]] == ["Kim"]
