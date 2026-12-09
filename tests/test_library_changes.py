"""Organising the Library on disk never costs a Reading Position (ADR 0001).

Each test reads to a place, changes the Library's files, and starts the app again: the
startup scan is what notices the change.
"""

import itertools
import os
import shutil

import pytest

from tests.test_shelf import shelf

_sequence = itertools.count(1)


def read_to(client, book_id: str, page: int) -> None:
    response = client.put(
        f"/api/books/{book_id}/position",
        json={
            "format": "pdf",
            "locator": {"type": "page", "value": page},
            "zoom": "page-width",
            "scroll_ratio": 0.5,
            "writer": "reader-1",
            "sequence": next(_sequence),
        },
    )
    assert response.status_code == 204


def page_of(client, book_id: str) -> int | None:
    response = client.get(f"/api/books/{book_id}/position")
    assert response.status_code == 200
    position = response.json()["position"]
    return position["locator"]["value"] if position else None


def test_renaming_a_book_file_keeps_the_book_and_its_place(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    kim = shelf(client)["Kim"]["book_id"]
    read_to(client, kim, 6)

    (library.root / "Fiction/Kim.pdf").rename(library.root / "Fiction/Kim - Rudyard Kipling.pdf")
    client = start_app()

    book = shelf(client)["Kim"]
    assert (book["book_id"], book["author"]) == (kim, "Rudyard Kipling")
    assert page_of(client, kim) == 6


def test_moving_a_book_file_into_a_read_folder_keeps_the_book_and_its_place(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    kim = shelf(client)["Kim"]["book_id"]
    read_to(client, kim, 6)

    (library.root / "Fiction/Read").mkdir()
    (library.root / "Fiction/Kim.pdf").rename(library.root / "Fiction/Read/Kim.pdf")
    client = start_app()

    assert [book["book_id"] for book in shelf(client).values()] == [kim]
    assert page_of(client, kim) == 6


def test_a_rename_that_only_changes_case_is_not_a_move(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    kim = shelf(client)["Kim"]["book_id"]
    read_to(client, kim, 6)

    (library.root / "Fiction/Kim.pdf").rename(library.root / "Fiction/KIM.pdf")
    client = start_app()

    books = shelf(client)
    assert list(books) == ["KIM"] and books["KIM"]["book_id"] == kim
    assert page_of(client, kim) == 6


def test_identical_copies_in_two_categories_are_one_book_in_both(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.copy("Fiction/Kim.pdf", "Non-fiction/Kim.pdf")

    books = shelf(start_app())

    assert list(books) == ["Kim"]
    assert books["Kim"]["categories"] == ["Fiction", "Non-fiction"]


def test_with_one_copy_deleted_the_content_comes_from_the_other(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.copy("Fiction/Kim.pdf", "Non-fiction/Kim.pdf")
    content = library.bytes_of("Fiction/Kim.pdf")
    client = start_app()
    kim = shelf(client)["Kim"]

    (library.root / "Fiction/Kim.pdf").unlink()

    assert client.get(kim["content_url"]).content == content  # before any scan notices
    restarted = start_app()
    assert shelf(restarted)["Kim"]["categories"] == ["Non-fiction"]
    assert restarted.get(kim["content_url"]).content == content


def test_a_book_with_every_copy_gone_is_missing_and_keeps_its_place(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Shogun.pdf", pages=10)
    client = start_app()
    kim = shelf(client)["Kim"]["book_id"]
    read_to(client, kim, 6)

    (library.root / "Fiction/Kim.pdf").rename(tmp_path / "Kim.pdf")
    client = start_app()

    assert list(shelf(client)) == ["Shogun"]
    assert page_of(client, kim) == 6


def test_a_missing_book_comes_back_with_its_place_wherever_it_returns(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    kim = shelf(client)["Kim"]["book_id"]
    read_to(client, kim, 6)
    (library.root / "Fiction/Kim.pdf").rename(tmp_path / "Kim.pdf")
    start_app()

    (tmp_path / "Kim.pdf").rename(library.root / "Kim, found again.pdf")
    client = start_app()

    book = shelf(client)["Kim, found again"]
    assert (book["book_id"], book["categories"]) == (kim, ["Uncategorized"])
    assert page_of(client, kim) == 6


def test_a_file_replaced_in_place_gives_the_new_book_the_old_place(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    read_to(client, old, 6)

    library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")
    client = start_app()

    [book] = shelf(client).values()
    assert book["book_id"] != old
    assert page_of(client, book["book_id"]) == 6


def test_no_carry_over_when_the_old_book_still_has_another_file(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    library.copy("Fiction/Kim.pdf", "Fiction/Read/Kim.pdf")
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    read_to(client, old, 6)

    library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")
    client = start_app()

    new = next(book for book in client.get("/api/books").json()["books"] if book["book_id"] != old)
    assert page_of(client, new["book_id"]) is None
    assert page_of(client, old) == 6


def test_a_file_replaced_in_place_keeps_its_open_tab(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    library.pdf("Fiction/Shogun.pdf", pages=10)
    client = start_app()
    books = shelf(client)
    old, shogun = books["Kim"]["book_id"], books["Shogun"]["book_id"]
    client.put(
        "/api/reader-tabs",
        json={"book_ids": [shogun, old], "active": old, "writer": "reader-1", "sequence": next(_sequence)},
    )

    library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")
    client = start_app()

    new = shelf(client)["Kim"]["book_id"]
    assert client.get("/api/reader-tabs").json() == {"book_ids": [shogun, new], "active": new}


def test_a_book_that_already_had_its_own_place_keeps_it(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    better = library.pdf("Elsewhere/Kim.pdf", pages=12, text="a better scan")
    client = start_app()
    books = {book["categories"][0]: book["book_id"] for book in client.get("/api/books").json()["books"]}
    read_to(client, books["Fiction"], 6)
    read_to(client, books["Elsewhere"], 9)
    better.rename(tmp_path / "better.pdf")
    start_app()  # the better scan is Missing for a while

    (tmp_path / "better.pdf").replace(library.root / "Fiction/Kim.pdf")
    client = start_app()

    assert page_of(client, books["Elsewhere"]) == 9
    assert page_of(client, books["Fiction"]) == 6


def test_moving_another_book_onto_a_deleted_books_name_carries_nothing(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10, text="Kim")
    library.pdf("Fiction/Unsorted/Shogun.pdf", pages=10, text="a different book")
    client = start_app()
    kim = shelf(client)["Kim"]["book_id"]
    other = shelf(client)["Shogun"]["book_id"]
    read_to(client, kim, 6)

    (library.root / "Fiction/Kim.pdf").unlink()
    (library.root / "Fiction/Unsorted/Shogun.pdf").rename(library.root / "Fiction/Kim.pdf")
    client = start_app()

    assert shelf(client)["Kim"]["book_id"] == other
    assert page_of(client, other) is None
    assert page_of(client, kim) == 6  # Missing, its place kept for when it comes back


def test_the_replaced_book_keeps_its_own_place_in_case_it_comes_back(library, start_app, tmp_path):
    original = library.pdf("Fiction/Kim.pdf", pages=10, text="the original")
    kept = tmp_path / "original.pdf"
    shutil.copy2(original, kept)  # keeps its time on disk, as a move does
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    read_to(client, old, 6)
    library.pdf("Fiction/Kim.pdf", pages=12, text="saved over it by mistake")
    start_app()

    (library.root / "Fiction/Read").mkdir()
    kept.rename(library.root / "Fiction/Read/Kim.pdf")  # the original turns up again elsewhere
    client = start_app()

    assert page_of(client, old) == 6
    assert sorted(book["book_id"] == old for book in client.get("/api/books").json()["books"]) == [False, True]


def replace_kim_while_open(library, start_app) -> tuple:
    """Kim is read to page 6 and open in a tab; its file is then replaced in place and the
    app restarted. Returns the new client and the old and new Book IDs."""
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    read_to(client, old, 6)
    client.put("/api/reader-tabs", json={"book_ids": [old], "active": old, "writer": "reader-1", "sequence": next(_sequence)})
    library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")
    client = start_app()
    return client, old, shelf(client)["Kim"]["book_id"]


def test_a_late_save_for_the_replaced_book_goes_to_the_new_one(library, start_app):
    client, old, new = replace_kim_while_open(library, start_app)

    read_to(client, old, 8)  # from a page still showing the old Book, or its last beacon

    assert page_of(client, new) == 8
    assert page_of(client, old) == 6


def test_a_late_tab_set_naming_the_replaced_book_names_the_new_one(library, start_app):
    client, old, new = replace_kim_while_open(library, start_app)

    client.put("/api/reader-tabs", json={"book_ids": [old], "active": old, "writer": "reader-1", "sequence": next(_sequence)})

    assert client.get("/api/reader-tabs").json() == {"book_ids": [new], "active": new}


def test_once_the_replaced_book_is_back_its_saves_are_its_own(library, start_app, tmp_path):
    original = library.pdf("Fiction/Kim.pdf", pages=10, text="the original")
    kept = tmp_path / "original.pdf"
    shutil.copy2(original, kept)  # keeps its time on disk, as a move does
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    read_to(client, old, 6)
    library.pdf("Fiction/Kim.pdf", pages=12, text="saved over it by mistake")
    client = start_app()
    new = shelf(client)["Kim"]["book_id"]
    kept.rename(library.root / "Kim, the original.pdf")
    client = start_app()

    read_to(client, old, 9)

    assert (page_of(client, old), page_of(client, new)) == (9, 6)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_a_file_replaced_while_locked_still_carries_its_place_over(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    client = start_app()
    old = shelf(client)["Kim"]["book_id"]
    read_to(client, old, 6)
    replaced = library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")
    replaced.chmod(0)  # listed by the scan, but can't be read: locked mid-copy or by a sync tool
    try:
        client = start_app()
        assert shelf(client)["Kim"]["book_id"] == old  # not Missing
    finally:
        replaced.chmod(0o644)

    client = start_app()

    new = shelf(client)["Kim"]["book_id"]
    assert new != old
    assert page_of(client, new) == 6


def test_names_that_differ_beyond_case_are_different_paths(library, start_app):
    library.pdf("Fiction/Straße.pdf", pages=10, text="one book")
    client = start_app()
    read_to(client, shelf(client)["Straße"]["book_id"], 6)

    (library.root / "Fiction/Straße.pdf").unlink()
    library.pdf("Fiction/Strasse.pdf", pages=10, text="an unrelated book")
    client = start_app()

    assert page_of(client, shelf(client)["Strasse"]["book_id"]) is None
