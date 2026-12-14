"""Reading Positions: saved and read back through the API (ADR 0005)."""

import itertools
import json

import pytest

from tests.test_shelf import shelf

SAVE_FIELDS = ("format", "locator", "zoom", "scroll_ratio")
_sequence = itertools.count(1)


def position(page: int, zoom="page-width", scroll_ratio=0.25, writer="reader-1", sequence=None) -> dict:
    """A save as the reader sends it. Each page load of the reader is one writer, and
    numbers its saves so the server can tell an old one that arrived late."""
    return {
        "format": "pdf",
        "locator": {"type": "page", "value": page},
        "zoom": zoom,
        "scroll_ratio": scroll_ratio,
        "writer": writer,
        "sequence": next(_sequence) if sequence is None else sequence,
    }


def only(fields, save: dict) -> dict:
    return {key: save[key] for key in fields}


def test_a_saved_reading_position_reads_back_unchanged(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    assert client.put(url, json=position(7, zoom="page-width", scroll_ratio=0.4375)).status_code == 204

    saved = client.get(url).json()["position"]
    assert only(SAVE_FIELDS, saved) == only(SAVE_FIELDS, position(7, zoom="page-width", scroll_ratio=0.4375))


def test_a_post_with_a_json_body_as_sendbeacon_sends_it_is_a_save(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    # sendBeacon with a string body labels it text/plain.
    response = client.post(
        url,
        content=json.dumps(position(3, zoom=150, scroll_ratio=0.5)),
        headers={"content-type": "text/plain;charset=UTF-8"},
    )

    assert response.status_code == 204
    saved = client.get(url).json()["position"]
    assert (saved["locator"], saved["zoom"], saved["scroll_ratio"]) == ({"type": "page", "value": 3}, 150, 0.5)


def test_each_book_keeps_its_own_zoom(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Shogun.pdf", pages=10)
    client = start_app()
    books = shelf(client)
    kim, shogun = (f"/api/books/{books[title]['book_id']}/position" for title in ("Kim", "Shogun"))

    client.put(kim, json=position(2, zoom="page-fit"))
    client.put(shogun, json=position(5, zoom=125))

    assert client.get(kim).json()["position"]["zoom"] == "page-fit"
    assert client.get(shogun).json()["position"]["zoom"] == 125


def test_a_book_never_read_has_no_reading_position(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()

    response = client.get(f"/api/books/{shelf(client)['Kim']['book_id']}/position")

    assert response.json() == {"position": None}


def test_an_unknown_book_has_no_reading_position_to_read_or_save(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()

    assert client.get("/api/books/not-a-book/position").status_code == 404
    assert client.put("/api/books/not-a-book/position", json=position(2)).status_code == 404


@pytest.mark.parametrize(
    "change",
    [
        {"locator": {"type": "page", "value": 0}},
        {"locator": {"type": "page", "value": "7"}},
        {"locator": {"type": "epub_cfi", "value": "/6/4"}},
        {"format": "epub"},
        {"zoom": "fit-everything"},
        {"zoom": 0},
        {"zoom": 9.99},  # PDF.js shows 10% to 2500%
        {"zoom": 2500.01},
        {"zoom": "150"},
        {"writer": ""},
        {"sequence": -1},
        {"scroll_ratio": 1.5},
        {"scroll_ratio": -0.1},
        {"moved": "no"},
    ],
)
def test_an_invalid_reading_position_is_refused_and_the_saved_one_kept(library, start_app, change):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"
    client.put(url, json=position(4))

    assert client.put(url, json=position(9) | change).status_code == 422
    assert client.post(url, content=b"not json").status_code == 422

    assert client.get(url).json()["position"]["locator"]["value"] == 4


@pytest.mark.parametrize("zoom", [10, 2500])
def test_the_smallest_and_largest_zoom_the_viewer_shows_are_kept(library, start_app, zoom):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    assert client.put(url, json=position(2, zoom=zoom)).status_code == 204

    assert client.get(url).json()["position"]["zoom"] == zoom


def test_a_body_that_is_not_text_is_refused(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    assert client.post(url, content=b"\xff\xfe").status_code == 422


def test_an_older_save_that_arrives_late_does_not_replace_a_newer_one(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=50)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    client.post(url, json=position(5, writer="reader-1", sequence=8))  # the flush, arriving first
    client.put(url, json=position(3, writer="reader-1", sequence=7))  # the earlier save, arriving late

    assert client.get(url).json()["position"]["locator"]["value"] == 5


def test_the_first_save_after_a_reload_replaces_the_last_one_before_it(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=50)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"
    client.put(url, json=position(30, writer="reader-1", sequence=40))

    client.put(url, json=position(31, writer="reader-2", sequence=1))

    assert client.get(url).json()["position"]["locator"]["value"] == 31


def test_a_reading_position_says_who_saved_it(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=50)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    client.put(url, json=position(12, writer="ipad", sequence=4))

    saved = client.get(url).json()["position"]
    assert (saved["writer"], saved["sequence"]) == ("ipad", 4)


def test_a_save_that_did_not_move_keeps_the_place_another_device_saved_since(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=50)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"
    client.put(url, json=position(36, writer="pc", sequence=3))
    client.put(url, json=position(37, scroll_ratio=0.5, writer="ipad", sequence=1))

    # The PC's viewer, open for a minute without moving, says the Book is still open.
    assert client.put(url, json=position(36, writer="pc", sequence=4) | {"moved": False}).status_code == 204

    saved = client.get(url).json()["position"]
    assert (saved["locator"]["value"], saved["scroll_ratio"], saved["writer"]) == (37, 0.5, "ipad")


def test_a_save_that_did_not_move_is_kept_when_nothing_was_saved_before(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=50)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    client.put(url, json=position(1, scroll_ratio=0.5) | {"moved": False})

    assert only(SAVE_FIELDS, client.get(url).json()["position"]) == only(SAVE_FIELDS, position(1, scroll_ratio=0.5))
