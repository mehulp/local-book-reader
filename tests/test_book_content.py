from urllib.parse import unquote

import pytest

BOOK = "Fiction/Kim - Rudyard Kipling_351pages.pdf"


@pytest.fixture
def client_and_bytes(library, start_app):
    library.pdf(BOOK, pages=5)
    client = start_app()
    [book] = client.get("/api/books").json()["books"]
    return client, book["content_url"], library.bytes_of(BOOK)


def test_a_full_request_returns_the_whole_pdf(client_and_bytes):
    client, url, content = client_and_bytes

    response = client.get(url)

    assert response.status_code == 200
    assert response.content == content
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["accept-ranges"] == "bytes"
    disposition = unquote(response.headers["content-disposition"])
    assert disposition.startswith("inline")
    assert disposition.endswith("Kim - Rudyard Kipling_351pages.pdf")


def test_a_range_request_returns_just_those_bytes(client_and_bytes):
    client, url, content = client_and_bytes

    response = client.get(url, headers={"Range": "bytes=100-199"})

    assert response.status_code == 206
    assert response.content == content[100:200]
    assert response.headers["content-range"] == f"bytes 100-199/{len(content)}"


def test_a_suffix_range_returns_the_end_of_the_file(client_and_bytes):
    client, url, content = client_and_bytes

    response = client.get(url, headers={"Range": "bytes=-64"})

    assert response.status_code == 206
    assert response.content == content[-64:]


def test_an_unsatisfiable_range_is_refused(client_and_bytes):
    client, url, content = client_and_bytes

    response = client.get(url, headers={"Range": f"bytes={len(content)}-"})

    assert response.status_code == 416
    assert response.headers["content-range"] == f"bytes */{len(content)}"


def test_an_unknown_book_is_not_found(client_and_bytes):
    client, _, _ = client_and_bytes

    assert client.get("/api/books/not-a-book/content").status_code == 404
