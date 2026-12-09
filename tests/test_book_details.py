"""Titles and Authors from file names, real page counts, Covers and Unreadable Books."""

import os

import pymupdf
import pytest

from tests.test_shelf import shelf

JPEG_MAGIC = b"\xff\xd8\xff"


@pytest.mark.parametrize(
    ("file_name", "title", "author"),
    [
        ("Deep Work - Cal Newport_190pages (2).pdf", "Deep Work", "Cal Newport"),
        ("Mahabharat (Hindi)_228pages.pdf", "Mahabharat (Hindi)", None),
        (
            "Armageddon Averted - The Soviet Collapse 1970-2000 - Stephen Kotkin_250pages.pdf",
            "Armageddon Averted - The Soviet Collapse 1970-2000",
            "Stephen Kotkin",
        ),
        ("A Billion Wicked Thoughts - Ogi Ogas & Sai Gaddam_402pages.pdf", "A Billion Wicked Thoughts", "Ogi Ogas & Sai Gaddam"),
        ("Shogun - James Clavell_810pages.PDF", "Shogun", "James Clavell"),
        ("Loose Notes.pdf", "Loose Notes", None),
    ],
)
def test_title_and_author_come_from_the_file_name(library, start_app, file_name, title, author):
    library.pdf(f"Fiction/{file_name}")

    [book] = start_app().get("/api/books").json()["books"]

    assert (book["title"], book["author"]) == (title, author)


def test_the_page_count_comes_from_the_file_not_its_name(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf", pages=3)

    assert shelf(start_app())["Kim"]["page_count"] == 3


def test_every_readable_book_has_a_cover_of_its_first_page(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf", pages=3)
    client = start_app()
    book = shelf(client)["Kim"]

    response = client.get(book["cover_url"])

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content.startswith(JPEG_MAGIC)
    assert "immutable" in response.headers["cache-control"]


def test_restarting_with_unchanged_files_does_not_remake_covers(library, config, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf")
    book_id = shelf(start_app())["Kim"]["book_id"]
    cover_file = config.reader_state_dir / "covers" / f"{book_id}.jpg"
    made_at = cover_file.stat().st_mtime_ns

    start_app()

    assert cover_file.stat().st_mtime_ns == made_at


def test_a_deleted_cover_is_made_again_on_the_next_start(library, config, start_app):
    library.pdf("Fiction/Kim.pdf")
    book_id = shelf(start_app())["Kim"]["book_id"]
    cover_file = config.reader_state_dir / "covers" / f"{book_id}.jpg"
    cover_file.unlink()

    client = start_app()

    assert cover_file.is_file()
    assert client.get(f"/api/books/{book_id}/cover").content.startswith(JPEG_MAGIC)


def test_password_protected_and_damaged_pdfs_are_unreadable_books(library, start_app):
    library.pdf("Fiction/Locked - Someone_100pages.pdf", password="secret")
    library.truncated_pdf("Fiction/Cut Off - Someone_200pages.pdf")
    library.file("Fiction/Not Really A PDF.pdf", b"this is not a pdf")
    library.pdf("Fiction/Fine.pdf", pages=2)
    client = start_app()

    books = shelf(client)

    for title in ("Locked", "Cut Off", "Not Really A PDF"):
        assert books[title]["unreadable"] is True
        assert books[title]["page_count"] is None
        cover = client.get(books[title]["cover_url"])
        assert cover.status_code == 200
        assert cover.headers["content-type"].startswith("image/svg+xml")
    assert books["Fine"]["unreadable"] is False
    assert books["Fine"]["page_count"] == 2


def test_a_pdf_with_only_an_owner_password_is_readable(library, start_app):
    # Permission-only protection doesn't stop anyone opening the file, PDF.js included.
    import pymupdf

    path = library.pdf("Fiction/Restricted.pdf", pages=2)
    document = pymupdf.open(path)
    restricted = path.with_name("restricted.tmp")
    document.save(restricted, encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", permissions=0)
    document.close()
    restricted.replace(path)

    book = shelf(start_app())["Restricted"]

    assert (book["unreadable"], book["page_count"]) == (False, 2)


def test_an_unknown_books_cover_is_not_found(library, start_app):
    library.pdf("Fiction/Kim.pdf")

    assert start_app().get("/api/books/not-a-book/cover").status_code == 404


def test_a_pdf_locked_when_inspected_is_not_unreadable_and_is_inspected_next_start(
    library, start_app, locked_when_inspected
):
    locked_when_inspected.add(library.pdf("Fiction/Kim.pdf", pages=2))

    book = shelf(start_app())["Kim"]
    assert (book["unreadable"], book["page_count"]) == (False, None)

    locked_when_inspected.clear()
    book = shelf(start_app())["Kim"]
    assert (book["unreadable"], book["page_count"]) == (False, 2)


def test_a_locked_copy_is_passed_over_for_another_copy_of_the_book(
    library, start_app, locked_when_inspected
):
    library.pdf("Fiction/Kim.pdf", pages=2)
    locked_when_inspected.add(library.copy("Fiction/Kim.pdf", "Classics/Kim.pdf"))

    book = shelf(start_app())["Kim"]

    assert (book["unreadable"], book["page_count"]) == (False, 2)


def test_a_readable_book_stays_readable_when_its_cover_is_remade_while_locked(
    library, config, start_app, locked_when_inspected
):
    path = library.pdf("Fiction/Kim.pdf", pages=2)
    book_id = shelf(start_app())["Kim"]["book_id"]
    (config.reader_state_dir / "covers" / f"{book_id}.jpg").unlink()
    locked_when_inspected.add(path)

    client = start_app()

    book = shelf(client)["Kim"]
    assert (book["unreadable"], book["page_count"]) == (False, 2)
    assert client.get(book["cover_url"]).headers["content-type"].startswith("image/svg+xml")


def test_the_shelf_still_starts_when_covers_cant_be_saved(library, config, start_app):
    if os.geteuid() == 0:
        pytest.skip("root ignores file permissions")
    library.pdf("Fiction/Kim.pdf", pages=2)
    covers_folder = config.reader_state_dir / "covers"
    covers_folder.mkdir(parents=True)
    covers_folder.chmod(0o555)  # as when the drive is full or antivirus blocks the write
    try:
        client = start_app()
        book = shelf(client)["Kim"]
        assert (book["unreadable"], book["page_count"]) == (False, 2)
        assert client.get(book["cover_url"]).headers["content-type"].startswith("image/svg+xml")
    finally:
        covers_folder.chmod(0o755)

    client = start_app()

    assert client.get(book["cover_url"]).content.startswith(JPEG_MAGIC)


@pytest.mark.parametrize("page_size", [(50, 3000), (3000, 50)], ids=["tall", "wide"])
def test_an_oddly_shaped_first_page_still_gets_a_cover_of_ordinary_size(library, start_app, page_size):
    library.pdf("Fiction/Strip.pdf", page_size=page_size)
    client = start_app()
    book = shelf(client)["Strip"]

    cover = pymupdf.Pixmap(client.get(book["cover_url"]).content)

    assert book["unreadable"] is False
    assert cover.width <= 300 and cover.height <= 600
