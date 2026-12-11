"""Bookmarks: pages saved in a Book, each with a label and maybe a Note, to jump back to
(#38, #39)."""

import pytest

from tests.test_continue_reading import Reader


def page_locator(number) -> dict:
    return {"type": "page", "value": number}


def add_bookmark(client, book_id: str, page: int, label: str | None = None, note: str | None = None) -> dict:
    body = {"format": "pdf", "locator": page_locator(page)}
    body |= ({"label": label} if label is not None else {}) | ({"note": note} if note is not None else {})
    response = client.post(f"/api/books/{book_id}/bookmarks", json=body)
    assert response.status_code == 201, response.text
    return response.json()["bookmark"]


def edit_bookmark(client, book_id: str, bookmark_id: int, change: dict):
    return client.put(f"/api/books/{book_id}/bookmarks/{bookmark_id}", json=change)


def listed(client, book_id: str) -> list[dict]:
    response = client.get(f"/api/books/{book_id}/bookmarks")
    assert response.status_code == 200
    return response.json()["bookmarks"]


def bookmarks(client, book_id: str) -> list[tuple[int, str]]:
    return [(bookmark["locator"]["value"], bookmark["label"]) for bookmark in listed(client, book_id)]


def notes(client, book_id: str) -> list[tuple[str, str]]:
    return [(bookmark["label"], bookmark["note"]) for bookmark in listed(client, book_id)]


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


def test_a_bookmark_can_be_made_with_a_note(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]

    added = add_bookmark(reader.client, kim, 7, "The lama", "He seeks the River.\n\nKim follows him.")
    add_bookmark(reader.client, kim, 9, "Bare")

    assert added["note"] == "He seeks the River.\n\nKim follows him."
    assert notes(reader.client, kim) == [("The lama", "He seeks the River.\n\nKim follows him."), ("Bare", "")]


def test_a_bookmarks_label_and_note_can_be_edited(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app(clock))
    kim = reader.ids["Kim"]
    added = add_bookmark(reader.client, kim, 7, "The lama")
    clock.advance(seconds=5)

    response = edit_bookmark(reader.client, kim, added["bookmark_id"], {"label": " The River ", "note": "Found it."})

    assert response.status_code == 200, response.text
    edited = response.json()["bookmark"]
    assert (edited["locator"], edited["label"], edited["note"]) == (page_locator(7), "The River", "Found it.")
    assert edited["created_at"] == added["created_at"]
    assert edited["updated_at"] > added["updated_at"]
    assert notes(reader.client, kim) == [("The River", "Found it.")]


def test_an_edit_with_no_label_labels_the_bookmark_by_its_page(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]
    added = add_bookmark(reader.client, kim, 7, "The lama", "A Note")

    assert edit_bookmark(reader.client, kim, added["bookmark_id"], {"label": None}).status_code == 200

    assert notes(reader.client, kim) == [("Page 7", "A Note")]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({"label": "The River"}, ("The River", "A Note")),
        ({"note": "Another Note"}, ("The lama", "Another Note")),
        ({"note": ""}, ("The lama", "")),
        ({}, ("The lama", "A Note")),
    ],
)
def test_an_edit_leaves_what_it_does_not_send_as_it_was(library, start_app, change, expected):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]
    added = add_bookmark(reader.client, kim, 7, "The lama", "A Note")

    assert edit_bookmark(reader.client, kim, added["bookmark_id"], change).status_code == 200

    assert notes(reader.client, kim) == [expected]


def test_a_note_is_kept_as_it_was_written_and_one_of_only_whitespace_is_no_note(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]
    poem = "    Indented verse,\n      more indented.\n\n"

    indented = add_bookmark(reader.client, kim, 3, "A poem", poem)
    blank = add_bookmark(reader.client, kim, 4, "Blank", " \n\t ")
    edited = edit_bookmark(reader.client, kim, indented["bookmark_id"], {"note": "  \n"}).json()["bookmark"]

    assert (indented["note"], blank["note"], edited["note"]) == (poem, "", "")


def test_an_edit_that_changes_nothing_leaves_the_bookmark_as_it_was(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app(clock))
    kim = reader.ids["Kim"]
    added = add_bookmark(reader.client, kim, 7, "The lama", "A Note")
    clock.advance(seconds=5)

    edited = edit_bookmark(reader.client, kim, added["bookmark_id"], {"label": "The lama", "note": "A Note"}).json()

    assert edited["bookmark"]["updated_at"] == added["updated_at"]


@pytest.mark.parametrize(
    "change",
    [
        {"locator": page_locator(9)},
        {"format": "pdf"},
        {"label": "x" * 121},
        {"label": "   "},
        {"note": "x" * 20_001},
        {"note": 7},
    ],
)
def test_an_invalid_edit_is_refused(library, start_app, change):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]
    added = add_bookmark(reader.client, kim, 7, "The lama", "A Note")

    response = edit_bookmark(reader.client, kim, added["bookmark_id"], {"label": "Fine"} | change)

    assert response.status_code == 422
    assert bookmarks(reader.client, kim) == [(7, "The lama")]
    assert notes(reader.client, kim) == [("The lama", "A Note")]


def test_a_note_of_20000_characters_is_kept_whole_and_one_longer_is_refused(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]

    assert add_bookmark(reader.client, kim, 3, "Long", "x" * 20_000)["note"] == "x" * 20_000
    for note in ["x" * 20_001, "x" * 20_000 + "\n"]:
        body = {"format": "pdf", "locator": page_locator(4), "note": note}
        assert reader.client.post(f"/api/books/{kim}/bookmarks", json=body).status_code == 422
    assert bookmarks(reader.client, kim) == [(3, "Long")]


def test_a_bookmark_can_be_deleted(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]
    lama = add_bookmark(reader.client, kim, 7, "The lama", "A Note")
    add_bookmark(reader.client, kim, 9, "The Great Game")

    assert reader.client.delete(f"/api/books/{kim}/bookmarks/{lama['bookmark_id']}").status_code == 204

    assert bookmarks(reader.client, kim) == [(9, "The Great Game")]
    assert reader.client.delete(f"/api/books/{kim}/bookmarks/{lama['bookmark_id']}").status_code == 404


def test_an_unknown_bookmark_cannot_be_edited_or_deleted(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20)
    library.pdf("Fiction/Amy.pdf", pages=20)
    reader = Reader(start_app())
    kim, amy = reader.ids["Kim"], reader.ids["Amy"]
    kims = add_bookmark(reader.client, kim, 7, "The lama")["bookmark_id"]

    for book_id, bookmark_id in [(kim, kims + 100), (kim, 2**63), (amy, kims), ("not-a-book", kims)]:
        url = f"/api/books/{book_id}/bookmarks/{bookmark_id}"
        assert edit_bookmark(reader.client, book_id, bookmark_id, {"label": "Taken"}).status_code == 404
        assert reader.client.delete(url).status_code == 404
    assert notes(reader.client, kim) == [("The lama", "")]


def test_a_tab_still_showing_a_replaced_file_edits_and_deletes_the_carried_over_bookmarks(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=20, text="a poor scan")
    client = start_app()
    old = Reader(client).ids["Kim"]
    add_bookmark(client, old, 7, "The lama", "First line\nSecond line")
    add_bookmark(client, old, 9, "The Great Game")

    library.pdf("Fiction/Kim.pdf", pages=20, text="a better scan")
    client = start_app()
    new = Reader(client).ids["Kim"]
    assert notes(client, new) == [("The lama", "First line\nSecond line"), ("The Great Game", "")]

    lama, game = (bookmark["bookmark_id"] for bookmark in listed(client, old))
    assert edit_bookmark(client, old, lama, {"label": "The River"}).status_code == 200
    assert client.delete(f"/api/books/{old}/bookmarks/{game}").status_code == 204
    assert notes(client, new) == [("The River", "First line\nSecond line")]
