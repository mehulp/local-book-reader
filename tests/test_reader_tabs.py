"""The Reader Tabs: the set of open Books, saved and read back whole."""

import itertools

import pytest

from tests.test_shelf import shelf

_sequence = itertools.count(1)


def tab_set(book_ids: list[str], active: str | None, writer="reader-1", sequence=None) -> dict:
    return {
        "book_ids": book_ids,
        "active": active,
        "writer": writer,
        "sequence": next(_sequence) if sequence is None else sequence,
    }


@pytest.fixture
def three_books(library, start_app):
    for title in ("Kim", "Shogun", "Sapiens"):
        library.pdf(f"Fiction/{title}.pdf")
    client = start_app()
    books = shelf(client)
    return client, [books[title]["book_id"] for title in ("Shogun", "Kim", "Sapiens")]


def test_with_no_books_open_the_tab_set_is_empty(three_books):
    client, _ = three_books

    assert client.get("/api/reader-tabs").json() == {"book_ids": [], "active": None}


def test_a_replaced_tab_set_reads_back_in_order_with_its_active_tab(three_books):
    client, (shogun, kim, sapiens) = three_books
    client.put("/api/reader-tabs", json=tab_set([kim, shogun], kim))

    assert client.put("/api/reader-tabs", json=tab_set([shogun, kim, sapiens], sapiens)).status_code == 204

    assert client.get("/api/reader-tabs").json() == {"book_ids": [shogun, kim, sapiens], "active": sapiens}


def test_closing_every_tab_leaves_an_empty_set(three_books):
    client, (shogun, kim, _) = three_books
    client.put("/api/reader-tabs", json=tab_set([shogun, kim], kim))

    assert client.put("/api/reader-tabs", json=tab_set([], None)).status_code == 204

    assert client.get("/api/reader-tabs").json() == {"book_ids": [], "active": None}


def test_the_shelf_can_be_showing_with_tabs_open(three_books):
    client, (shogun, kim, _) = three_books

    client.put("/api/reader-tabs", json=tab_set([shogun, kim], None))

    assert client.get("/api/reader-tabs").json() == {"book_ids": [shogun, kim], "active": None}


@pytest.mark.parametrize(
    "make",
    [
        lambda shogun, kim: tab_set([shogun, kim, shogun], kim),  # a Book in two tabs
        lambda shogun, kim: tab_set([shogun], kim),  # active but not open
        lambda shogun, kim: tab_set([shogun, "not-a-book"], shogun),
        lambda shogun, kim: tab_set([shogun], shogun, writer=""),
        lambda shogun, kim: tab_set([shogun], shogun, sequence=-1),
    ],
    ids=["duplicate", "active-not-open", "unknown-book", "no-writer", "negative-sequence"],
)
def test_an_invalid_tab_set_is_refused_and_the_saved_one_kept(three_books, make):
    client, (shogun, kim, sapiens) = three_books
    client.put("/api/reader-tabs", json=tab_set([sapiens], sapiens))

    assert client.put("/api/reader-tabs", json=make(shogun, kim)).status_code == 422

    assert client.get("/api/reader-tabs").json() == {"book_ids": [sapiens], "active": sapiens}


def test_an_older_tab_set_that_arrives_late_does_not_replace_a_newer_one(three_books):
    client, (shogun, kim, sapiens) = three_books
    client.put("/api/reader-tabs", json=tab_set([shogun, kim, sapiens], sapiens, sequence=101))
    client.put("/api/reader-tabs", json=tab_set([shogun, kim], kim, sequence=100))  # sent first

    assert client.get("/api/reader-tabs").json()["book_ids"] == [shogun, kim, sapiens]

    # A new page load of the reader is a new writer, and always replaces it.
    client.put("/api/reader-tabs", json=tab_set([kim], kim, writer="reader-2", sequence=1))
    assert client.get("/api/reader-tabs").json() == {"book_ids": [kim], "active": kim}


def test_the_tab_set_survives_a_restart(library, three_books, start_app):
    client, (shogun, kim, _) = three_books
    client.put("/api/reader-tabs", json=tab_set([kim, shogun], shogun))

    assert start_app().get("/api/reader-tabs").json() == {"book_ids": [kim, shogun], "active": shogun}
