"""The Library drive may not be plugged in when the server starts, or may be unplugged
while it runs: the server carries on, creates nothing anywhere, holds nothing open on a
drive that has gone, and opens the Library once the drive is there."""

import os
from pathlib import Path

import pytest

from reader.config import Config
from tests.conftest import scan_finished
from tests.library import SampleLibrary


pytestmark = pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="needs /proc to list open files")


@pytest.fixture
def missing_root(tmp_path) -> Path:
    return tmp_path / "E drive" / "Pdf books"  # the drive isn't plugged in


@pytest.fixture
def config(missing_root) -> Config:
    return Config(library_root=missing_root)


def test_without_its_drive_the_library_is_unavailable_and_nothing_is_created(missing_root, start_app, tmp_path):
    client = start_app(wait_for_scan=False)

    assert client.get("/api/library").json() == {
        "available": False,
        "reason": "not_found",
        "library_root": str(missing_root),
    }
    assert client.get("/api/health").status_code == 200  # the server itself is up
    for route in ["/api/books", "/api/categories", "/api/scan-status", "/api/continue-reading", "/api/reader-tabs"]:
        response = client.get(route)
        assert (route, response.status_code, response.json()) == (
            route,
            503,
            {"detail": "Library drive not found", "reason": "not_found"},
        )
    assert list(tmp_path.rglob("*")) == []  # no Reader State, nor any folder, anywhere


def test_once_the_drive_is_there_the_library_opens_without_a_restart(missing_root, start_app):
    client = start_app(wait_for_scan=False)
    assert client.get("/api/library").json()["available"] is False

    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf")  # the drive is plugged in

    assert client.get("/api/library").json()["available"] is True
    assert (missing_root / ".reader_state" / "reader.db").is_file()
    scan_finished(client)
    assert titles(client) == ["Kim"]


def test_a_drive_unplugged_while_open_is_noticed_and_opens_again_once_back(missing_root, start_app, tmp_path):
    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf")
    client = start_app()
    assert titles(client) == ["Kim"]

    missing_root.rename(tmp_path / "unplugged")

    assert client.post("/api/heartbeat").json() == {"library_available": False}
    assert client.get("/api/library").json()["reason"] == "not_found"
    assert client.get("/api/books").status_code == 503
    assert open_reader_state_files() == []  # let go of, so nothing holds the drive

    (tmp_path / "unplugged").rename(missing_root)

    assert client.get("/api/library").json()["available"] is True
    scan_finished(client)
    assert titles(client) == ["Kim"]


def test_reader_data_that_cannot_be_opened_is_told_apart_from_a_missing_drive(missing_root, start_app):
    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf")
    (missing_root / ".reader_state").write_bytes(b"not a folder")  # as unusable as a read-only drive

    client = start_app(wait_for_scan=False)

    assert client.get("/api/library").json()["reason"] == "cant_open"
    response = client.get("/api/books")
    assert (response.status_code, response.json()) == (
        503,
        {"detail": "Couldn't open the Library's reader data", "reason": "cant_open"},
    )


def test_a_library_that_fails_to_open_part_way_holds_nothing_open(missing_root, start_app):
    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf")
    (missing_root / ".reader_state").mkdir()
    (missing_root / ".reader_state" / "covers").write_bytes(b"not a folder")  # opens the Reader State, then fails

    client = start_app(wait_for_scan=False)
    for _ in range(3):
        assert client.get("/api/books").status_code == 503

    assert open_reader_state_files() == []


def titles(client) -> list[str]:
    return [book["title"] for book in client.get("/api/books").json()["books"]]


def open_reader_state_files() -> list[str]:
    held = []
    for fd in os.listdir("/proc/self/fd"):
        try:
            target = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue
        if "/.reader_state/" in target:
            held.append(target)
    return held
