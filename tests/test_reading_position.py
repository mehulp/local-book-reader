"""Reading Positions: saved and read back through the API (ADR 0005)."""

import json

import pytest

from tests.test_shelf import shelf


def position(page: int, zoom="page-width", scroll_ratio=0.25) -> dict:
    return {
        "format": "pdf",
        "locator": {"type": "page", "value": page},
        "zoom": zoom,
        "scroll_ratio": scroll_ratio,
    }


def test_a_saved_reading_position_reads_back_unchanged(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    url = f"/api/books/{shelf(client)['Kim']['book_id']}/position"

    assert client.put(url, json=position(7, zoom="page-width", scroll_ratio=0.4375)).status_code == 204

    saved = client.get(url).json()["position"]
    assert {key: saved[key] for key in ("format", "locator", "zoom", "scroll_ratio")} == position(
        7, zoom="page-width", scroll_ratio=0.4375
    )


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
        {"zoom": "150"},
        {"scroll_ratio": 1.5},
        {"scroll_ratio": -0.1},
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
