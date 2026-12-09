"""Scanning in the background: launch never waits for a scan, a Rescan can be asked for,
and files still being written are left alone until they're complete."""

import os
from pathlib import Path

import pytest

from tests.conftest import rescan, scan_finished
from tests.test_shelf import shelf


def titles(client) -> list[str]:
    return sorted(shelf(client))


def test_the_shelf_answers_from_what_is_known_before_the_scan_finishes(library, start_app, held_fingerprints):
    library.pdf("Fiction/Kim.pdf")
    start_app()
    held_fingerprints.paths.add(library.pdf("Fiction/Shogun.pdf"))

    client = start_app(wait_for_scan=False)
    held_fingerprints.wait_until_reached()

    assert titles(client) == ["Kim"]
    assert client.get("/api/scan-status").json()["running"] is True
    held_fingerprints.release()
    scan_finished(client)
    assert titles(client) == ["Kim", "Shogun"]


def test_scan_status_reports_progress(library, start_app, held_fingerprints):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")
    held_fingerprints.paths.add(library.pdf("Fiction/Dune.pdf"))

    client = start_app(wait_for_scan=False)
    held_fingerprints.wait_until_reached()
    status = client.get("/api/scan-status").json()

    assert status["running"] is True
    assert status["stage"] == "checking"
    assert status["total"] == 3
    assert 0 <= status["done"] < 3
    held_fingerprints.release()
    status = scan_finished(client)
    assert (status["running"], status["stage"]) == (False, None)


def test_a_finished_scan_says_the_shelf_changed(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    before = client.get("/api/scan-status").json()["shelf_version"]
    library.pdf("Fiction/Shogun.pdf")

    after = rescan(client)["shelf_version"]

    assert after != before


def test_rescan_finds_books_added_since_launch(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    library.pdf("Fiction/Shogun.pdf")

    rescan(client)

    assert titles(client) == ["Kim", "Shogun"]


def test_a_second_rescan_while_one_runs_starts_nothing(library, start_app, held_fingerprints):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    new = library.pdf("Fiction/Shogun.pdf")
    held_fingerprints.paths.add(new)
    first = client.post("/api/rescan")
    held_fingerprints.wait_until_reached()

    second = client.post("/api/rescan")

    assert (first.status_code, first.json()["started"]) == (202, True)
    assert (second.status_code, second.json()["started"]) == (202, False)
    assert second.json()["running"] is True
    held_fingerprints.release()
    scan_finished(client)
    assert held_fingerprints.taken[new] == 1  # one scan only
    assert titles(client) == ["Kim", "Shogun"]


def test_a_second_scan_of_an_unchanged_library_leaves_the_shelf_identical(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=10)
    library.pdf("Non-fiction/Sapiens.pdf", pages=3)
    library.copy("Fiction/Kim - Rudyard Kipling.pdf", "Classics/Kim.pdf")
    library.truncated_pdf("Fiction/Broken.pdf")
    client = start_app()
    first = client.get("/api/books").json()

    rescan(client)

    assert client.get("/api/books").json() == first


def test_a_file_changed_in_place_is_read_again(library, start_app):
    library.pdf("Fiction/Kim.pdf", text="a poor scan")
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    library.pdf("Fiction/Kim.pdf", text="a better scan")

    rescan(client)

    assert shelf(client)["Kim"]["book_id"] != old


def test_a_pdf_written_moments_ago_waits_for_a_later_scan(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")
    library.age("Fiction/Shogun.pdf", seconds=5)  # still being copied in

    client = start_app()
    assert titles(client) == ["Kim"]

    library.age("Fiction/Shogun.pdf", seconds=60)
    rescan(client)
    assert titles(client) == ["Kim", "Shogun"]


def test_a_pdf_that_grows_while_being_read_waits_until_it_is_stable(
    library, start_app, growing_while_fingerprinted
):
    library.pdf("Fiction/Kim.pdf")
    growing_while_fingerprinted.add(library.pdf("Fiction/Shogun.pdf"))

    client = start_app()
    assert titles(client) == ["Kim"]

    growing_while_fingerprinted.clear()  # the download finished
    library.age("Fiction/Shogun.pdf", seconds=60)
    rescan(client)
    assert titles(client) == ["Kim", "Shogun"]


def test_a_book_whose_file_is_being_rewritten_stays_on_the_shelf(library, start_app):
    library.pdf("Fiction/Kim.pdf", text="a poor scan")
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    library.pdf("Fiction/Kim.pdf", text="a better scan")
    library.age("Fiction/Kim.pdf", seconds=5)  # still being saved over

    rescan(client)
    assert shelf(client)["Kim"]["book_id"] == old  # not Missing meanwhile

    library.age("Fiction/Kim.pdf", seconds=60)
    rescan(client)
    assert shelf(client)["Kim"]["book_id"] != old


@pytest.mark.skipif(not Path("/proc/self/fd").is_dir(), reason="needs /proc to list open files")
def test_no_file_in_the_library_is_held_open(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=3)
    library.pdf("Fiction/Shogun.pdf")
    library.truncated_pdf("Fiction/Broken.pdf")
    client = start_app()
    book = shelf(client)["Kim"]
    assert client.get(book["content_url"]).status_code == 200
    assert client.get(book["cover_url"]).status_code == 200
    rescan(client)

    assert open_files_under(library.root) == []


def open_files_under(root: Path) -> list[str]:
    held = []
    for fd in os.listdir("/proc/self/fd"):
        try:
            target = os.readlink(f"/proc/self/fd/{fd}")
        except OSError:
            continue  # closed meanwhile
        if target.startswith(str(root) + os.sep) and "/.reader_state/" not in target:
            held.append(target)
    return held
