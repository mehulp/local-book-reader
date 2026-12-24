import os
import sqlite3
from datetime import UTC, datetime

from reader.config import Config
from tests.library import SampleLibrary
from tests.conftest import LOCAL, scan_finished

MiB = 1 << 20


def shelf(client) -> dict[str, dict]:
    response = client.get("/api/books")
    assert response.status_code == 200
    return {book["title"]: book for book in response.json()["books"]}


def test_pdfs_in_category_folders_and_their_subfolders_are_on_the_shelf(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf")
    library.pdf("Fiction/Game of Thrones/A Game of Thrones - George R R Martin_694pages.pdf")
    library.pdf("Non-fiction/Hussain Zaidi/Black Friday - S Hussain Zaidi_320pages.pdf")

    books = shelf(start_app())

    assert {title: book["categories"] for title, book in books.items()} == {
        "Kim": ["Fiction"],
        "A Game of Thrones": ["Fiction"],
        "Black Friday": ["Non-fiction"],
    }


def test_pdfs_directly_in_the_library_root_are_uncategorized(library, start_app):
    library.pdf("Loose Book.pdf")

    assert shelf(start_app())["Loose Book"]["categories"] == ["Uncategorized"]


def test_a_new_top_level_folder_becomes_a_category(library, start_app):
    library.pdf("Poetry/Gitanjali - Rabindranath Tagore_103pages.pdf")

    books = shelf(start_app())

    assert books["Gitanjali"]["categories"] == ["Poetry"]


def test_excluded_folders_dot_folders_and_reader_state_never_appear(library, start_app):
    library.pdf("Fiction/Kept.pdf")
    library.pdf("Misc - not books/Electricity Bill.pdf")
    library.pdf(".trash/Deleted.pdf")
    library.pdf("Fiction/.thumbnails/Hidden.pdf")
    library.pdf(".reader_state/Stray.pdf")

    assert list(shelf(start_app())) == ["Kept"]


def test_excluded_folders_come_from_config(library, tmp_path):
    from fastapi.testclient import TestClient

    from reader.app import create_app

    library.pdf("Misc - not books/Now Included.pdf")
    library.pdf("Fiction/Drafts/Unfinished.pdf")
    library.pdf("Fiction/Finished.pdf")
    config = Config(library_root=library.root, excluded_folders=("fiction\\drafts",))

    with TestClient(create_app(config), base_url=LOCAL) as client:
        scan_finished(client)
        assert sorted(shelf(client)) == ["Finished", "Now Included"]


def test_only_pdf_files_are_books(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf")
    library.file("Fiction/Kim - Rudyard Kipling.epub", b"PK\x03\x04 not really an epub")
    library.file("_sort_log.csv", b"from,to\n")
    library.pdf("Fiction/SHOUTING.PDF")

    assert sorted(shelf(start_app())) == ["Kim", "SHOUTING"]


def test_reader_state_is_created_inside_the_library_root_with_a_schema_version(library, start_app):
    library.pdf("Fiction/Kim.pdf")

    start_app()

    database = library.root / ".reader_state" / "reader.db"
    assert database.is_file()
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] >= 1


def test_restarting_on_an_existing_reader_state_keeps_the_shelf(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Non-fiction/Sapiens.pdf")
    before = shelf(start_app())

    assert shelf(start_app(wait_for_scan=False)) == before  # before its scan, too
    assert shelf(start_app()) == before


def test_byte_identical_files_are_one_book(library, start_app):
    library.pdf("Fiction/The Alchemist - Paulo Coelho_158pages.pdf")
    library.copy("Fiction/The Alchemist - Paulo Coelho_158pages.pdf", "Non-fiction/Alchemist copy.pdf")
    library.pdf("Fiction/Different Book.pdf")

    books = shelf(start_app())

    assert sorted(books) == ["Different Book", "The Alchemist"]
    assert books["The Alchemist"]["categories"] == ["Fiction", "Non-fiction"]
    assert len({book["book_id"] for book in books.values()}) == 2


def test_large_files_are_identified_by_their_size_and_sampled_content(library, start_app):
    # ADR 0001: size + first, middle and last 1 MiB. For a 5 MiB file the sampled
    # regions are [0, 1), [2, 3) and [4, 5) MiB.
    original = bytearray(os.urandom(5 * MiB))
    library.file("Fiction/a.pdf", bytes(original))
    library.file("Fiction/b.pdf", bytes(original))

    changed_in_middle = bytearray(original)
    changed_in_middle[int(2.5 * MiB)] ^= 0xFF
    library.file("Fiction/c.pdf", bytes(changed_in_middle))

    changed_outside_samples = bytearray(original)
    changed_outside_samples[int(1.5 * MiB)] ^= 0xFF
    library.file("Fiction/d.pdf", bytes(changed_outside_samples))

    library.file("Fiction/e.pdf", bytes(original) + b"\0")

    # a, b and d share a Book ID (d differs only where nothing is sampled); c and e don't.
    assert sorted(shelf(start_app())) == ["a", "c", "e"]


def test_a_book_says_when_its_latest_file_was_last_written(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.copy("Fiction/Kim.pdf", "Non-fiction/Kim.pdf")  # the same Book, in another folder
    library.dated("Fiction/Kim.pdf", datetime(2021, 3, 1, 8, 30, tzinfo=UTC))
    library.dated("Non-fiction/Kim.pdf", datetime(2023, 7, 9, 18, 0, tzinfo=UTC))

    client = start_app()

    assert shelf(client)["Kim"]["modified_at"] == "2023-07-09T18:00:00.000+00:00"
