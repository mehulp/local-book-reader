"""Bookmarks: pages saved in a Book, each with a label, to jump back to (#38)."""

import pytest

from tests.test_continue_reading import Reader


def page_locator(number) -> dict:
    return {"type": "page", "value": number}


def add_bookmark(client, book_id: str, page: int, label: str | None = None) -> dict:
    body = {"format": "pdf", "locator": page_locator(page)} | ({"label": label} if label is not None else {})
    response = client.post(f"/api/books/{book_id}/bookmarks", json=body)
    assert response.status_code == 201, response.text
    return response.json()["bookmark"]


def bookmarks(client, book_id: str) -> list[tuple[int, str]]:
    response = client.get(f"/api/books/{book_id}/bookmarks")
    assert response.status_code == 200
    return [(mark["locator"]["value"], mark["label"]) for mark in response.json()["bookmarks"]]


def test_bookmarks_are_listed_by_page_then_as_they_were_made(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app(clock))
    kim = reader.ids["Kim"]

    add_bookmark(reader.client, kim, 12, "The Great Game")
    clock.advance(seconds=1)
    add_bookmark(reader.client, kim, 7)
    clock.advance(seconds=1)
    added = add_bookmark(reader.client, kim, 7, "  The lama  ")

    assert (added["locator"], added["label"]) == (page_locator(7), "The lama")
    assert bookmarks(reader.client, kim) == [(7, "Page 7"), (7, "The lama"), (12, "The Great Game")]


@pytest.mark.parametrize(
    "change",
    [
        {"label": "x" * 121},
        {"label": "   "},
        {"locator": page_locator(0)},
        {"locator": page_locator("7")},
        {"locator": page_locator(7.5)},
        {"locator": {"type": "epub_cfi", "value": "/6/4"}},
        {"format": "epub"},
    ],
)
def test_an_invalid_bookmark_is_refused(library, start_app, change):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]

    body = {"format": "pdf", "locator": page_locator(7), "label": "Fine"} | change
    response = reader.client.post(f"/api/books/{kim}/bookmarks", json=body)

    assert response.status_code == 422
    assert bookmarks(reader.client, kim) == []


def test_a_label_of_120_characters_is_kept_whole(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())

    assert add_bookmark(reader.client, reader.ids["Kim"], 3, "x" * 120)["label"] == "x" * 120


def test_an_unknown_book_has_no_bookmarks(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()

    assert client.get("/api/books/not-a-book/bookmarks").status_code == 404
    body = {"format": "pdf", "locator": page_locator(1)}
    assert client.post("/api/books/not-a-book/bookmarks", json=body).status_code == 404


def test_a_renamed_or_missing_book_keeps_its_bookmarks(library, start_app, tmp_path):
    kim = library.pdf("Fiction/Kim.pdf", pages=20)
    client = start_app()
    kim_id = Reader(client).ids["Kim"]
    add_bookmark(client, kim_id, 7, "The lama")

    moved = kim.rename(library.root / "Fiction/Kim, moved.pdf")
    assert bookmarks(start_app(), kim_id) == [(7, "The lama")]

    moved.rename(tmp_path / "Kim.pdf")
    client = start_app()
    assert bookmarks(client, kim_id) == [(7, "The lama")]  # a Missing Book's are kept
    (tmp_path / "Kim.pdf").rename(library.root / "Fiction/Kim.pdf")
    assert bookmarks(start_app(), kim_id) == [(7, "The lama")]


def test_a_file_replaced_in_place_carries_its_bookmarks_over(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20, text="a poor scan")
    client = start_app()
    old = Reader(client).ids["Kim"]
    add_bookmark(client, old, 7, "The lama")
    add_bookmark(client, old, 15, "The Great Game")

    library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")
    client = start_app()

    new = Reader(client).ids["Kim"]
    assert new != old
    assert bookmarks(client, new) == [(7, "The lama"), (15, "The Great Game")]  # past its last page: kept


def test_a_book_that_already_had_its_own_bookmarks_keeps_them(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf", pages=20, text="a poor scan")
    better = library.pdf("Elsewhere/Kim.pdf", pages=20, text="a better scan")
    client = start_app()
    ids = {book["categories"][0]: book["book_id"] for book in client.get("/api/books").json()["books"]}
    add_bookmark(client, ids["Fiction"], 7, "From the poor scan")
    add_bookmark(client, ids["Elsewhere"], 9, "From the better scan")
    better.rename(tmp_path / "better.pdf")
    start_app()  # the better scan is Missing for a while

    (tmp_path / "better.pdf").replace(library.root / "Fiction/Kim.pdf")
    client = start_app()

    assert bookmarks(client, ids["Elsewhere"]) == [(9, "From the better scan")]


def test_a_tab_still_showing_a_replaced_file_bookmarks_the_book_that_replaced_it(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20, text="a poor scan")
    client = start_app()
    old = Reader(client).ids["Kim"]

    library.pdf("Fiction/Kim.pdf", pages=20, text="a better scan")
    client = start_app()
    add_bookmark(client, old, 4, "Added from the old tab")

    new = Reader(client).ids["Kim"]
    assert bookmarks(client, new) == [(4, "Added from the old tab")]
    assert bookmarks(client, old) == [(4, "Added from the old tab")]  # the old ID reads the new Book
