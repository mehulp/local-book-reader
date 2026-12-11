"""Reading Status: Not started and Reading are worked out; Finished is set by hand (#35)."""

from tests.conftest import rescan
from tests.test_continue_reading import Reader
from tests.test_shelf_filters import titles


def statuses(client) -> dict[str, str]:
    return {book["title"]: book["reading_status"] for book in client.get("/api/books").json()["books"]}


def test_a_new_book_is_not_started_and_a_book_read_past_page_1_is_reading(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Shogun.pdf", pages=10)
    reader = Reader(start_app())

    reader.read("Kim", 2)

    assert statuses(reader.client) == {"Kim": "reading", "Shogun": "not_started"}


def mark_finished(client, book_id: str) -> dict:
    response = client.put(f"/api/books/{book_id}/finished")
    assert response.status_code == 200
    return response.json()


def unmark_finished(client, book_id: str) -> dict:
    response = client.delete(f"/api/books/{book_id}/finished")
    assert response.status_code == 200
    return response.json()


def test_a_book_marked_finished_is_finished(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app())
    reader.read("Kim", 4)

    assert mark_finished(reader.client, reader.ids["Kim"]) == {"reading_status": "finished"}
    assert statuses(reader.client) == {"Kim": "finished"}


def test_a_finished_book_leaves_continue_reading_and_the_next_one_takes_its_place(library, start_app, clock):
    titles = [f"Book {number:02}" for number in range(1, 14)]
    for title in titles:
        library.pdf(f"Fiction/{title}.pdf", pages=5)
    reader = Reader(start_app(clock))
    for title in titles:
        clock.advance(seconds=5)
        reader.read(title, 2)

    mark_finished(reader.client, reader.ids["Book 13"])

    assert reader.continue_reading() == [f"Book {n:02}" for n in range(12, 0, -1)]


def test_unmarking_goes_back_to_what_reading_says_and_keeps_the_place(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Shogun.pdf", pages=10)
    reader = Reader(start_app())
    reader.read("Kim", 7, scroll_ratio=0.25)
    kim, shogun = reader.ids["Kim"], reader.ids["Shogun"]
    mark_finished(reader.client, kim)
    mark_finished(reader.client, shogun)  # never opened: read elsewhere, say

    assert unmark_finished(reader.client, kim) == {"reading_status": "reading"}
    assert unmark_finished(reader.client, shogun) == {"reading_status": "not_started"}
    assert statuses(reader.client) == {"Kim": "reading", "Shogun": "not_started"}
    position = reader.client.get(f"/api/books/{kim}/position").json()["position"]
    assert (position["locator"], position["scroll_ratio"]) == ({"type": "page", "value": 7}, 0.25)
    assert reader.continue_reading() == ["Kim"]


def test_marking_and_unmarking_twice_is_the_same_as_once(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app())
    kim = reader.ids["Kim"]

    mark_finished(reader.client, kim)
    assert mark_finished(reader.client, kim) == {"reading_status": "finished"}
    unmark_finished(reader.client, kim)
    assert unmark_finished(reader.client, kim) == {"reading_status": "not_started"}


def test_an_unknown_book_cannot_be_marked(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()

    assert client.put("/api/books/not-a-book/finished").status_code == 404
    assert client.delete("/api/books/not-a-book/finished").status_code == 404


def test_reading_more_of_a_finished_book_leaves_it_finished(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app(clock))
    reader.open_book("Kim")
    mark_finished(reader.client, reader.ids["Kim"])

    clock.advance(minutes=5)
    reader.read("Kim", 3)

    assert statuses(reader.client) == {"Kim": "finished"}
    assert reader.continue_reading() == []


def test_a_renamed_or_missing_book_keeps_its_mark(library, start_app, tmp_path):
    kim = library.pdf("Fiction/Kim.pdf", pages=10)
    client = start_app()
    mark_finished(client, Reader(client).ids["Kim"])

    moved = kim.rename(library.root / "Fiction/Kim, moved.pdf")
    assert statuses(start_app()) == {"Kim, moved": "finished"}

    moved.rename(tmp_path / "Kim.pdf")
    assert statuses(start_app()) == {}
    (tmp_path / "Kim.pdf").rename(library.root / "Fiction/Kim.pdf")
    assert statuses(start_app()) == {"Kim": "finished"}


def test_a_file_replaced_in_place_carries_its_mark_over(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    client = start_app()
    mark_finished(client, Reader(client).ids["Kim"])

    library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")

    assert statuses(start_app()) == {"Kim": "finished"}


def test_a_book_that_already_had_its_own_mark_keeps_it(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    better = library.pdf("Elsewhere/Kim.pdf", pages=12, text="a better scan")
    client = start_app()
    ids = {book["categories"][0]: book["book_id"] for book in client.get("/api/books").json()["books"]}
    mark_finished(client, ids["Fiction"])
    mark_finished(client, ids["Elsewhere"])
    unmark_finished(client, ids["Elsewhere"])  # its own mark: cleared
    better.rename(tmp_path / "better.pdf")
    start_app()  # the better scan is Missing for a while

    (tmp_path / "better.pdf").replace(library.root / "Fiction/Kim.pdf")

    assert statuses(start_app()) == {"Kim": "not_started"}


def test_books_started_before_phase_3_are_reading(library, config, start_app):
    """Builds a Reader State as Phase 2 left it (migrations 1 to 7), since no API makes
    one; what it shows is checked through the API."""
    import sqlite3

    from reader.fingerprint import book_id
    from reader.store import MIGRATIONS

    kim = library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Shogun.pdf", pages=10)
    config.reader_state_dir.mkdir()
    db = sqlite3.connect(config.reader_state_dir / "reader.db")
    for version, script in enumerate(MIGRATIONS[:7], start=1):
        db.executescript(f"BEGIN; {script} PRAGMA user_version = {version}; COMMIT;")
    db.execute("INSERT INTO books (book_id, format) VALUES (?, 'pdf')", (book_id(kim),))
    db.execute(
        "INSERT INTO reading_positions VALUES (?, 'pdf', 'page', '7', 'auto', 0.5,"
        " '2026-12-10T10:00:00.000+00:00', 'old', 1, 1)",
        (book_id(kim),),
    )
    db.commit()
    db.close()

    reader = Reader(start_app())

    assert statuses(reader.client) == {"Kim": "reading", "Shogun": "not_started"}
    assert reader.continue_reading() == ["Kim"]


def test_a_book_stays_reading_after_it_falls_out_of_continue_reading(library, start_app, clock):
    titles = [f"Book {number:02}" for number in range(1, 14)]
    for title in titles:
        library.pdf(f"Fiction/{title}.pdf", pages=5)
    reader = Reader(start_app(clock))
    for title in titles:
        clock.advance(seconds=5)
        reader.read(title, 2)

    assert "Book 01" not in reader.continue_reading()
    assert statuses(reader.client)["Book 01"] == "reading"


def test_a_book_read_on_page_1_for_a_minute_is_reading(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app(clock))
    reader.open_book("Kim")

    clock.advance(seconds=59)
    reader.read("Kim", 1, scroll_ratio=0.5)
    assert statuses(reader.client) == {"Kim": "not_started"}
    clock.advance(seconds=1)
    reader.read("Kim", 1, scroll_ratio=0.6)
    assert statuses(reader.client) == {"Kim": "reading"}


def status_of(client, book_id: str) -> str:
    response = client.get(f"/api/books/{book_id}/finished")
    assert response.status_code == 200
    return response.json()["reading_status"]


def test_a_tab_still_showing_a_replaced_file_reads_and_marks_the_book_that_replaced_it(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=10, text="a poor scan")
    client = start_app()
    old = Reader(client).ids["Kim"]
    assert status_of(client, old) == "not_started"
    mark_finished(client, old)

    library.pdf("Fiction/Kim.pdf", pages=12, text="a better scan")
    client = start_app()

    assert status_of(client, old) == "finished"  # the old Book ID, as an open tab still has it
    assert unmark_finished(client, old) == {"reading_status": "not_started"}
    assert statuses(client) == {"Kim": "not_started"}
    assert client.get("/api/books/not-a-book/finished").status_code == 404


# The status filter on the Shelf (#36)


def client_with_one_book_per_status(library, start_app):
    """Kim started, Shogun Finished, Sapiens never opened. Returns the client."""
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=10)
    library.pdf("Fiction/Shogun - James Clavell.pdf", pages=10)
    library.pdf("Non-fiction/Sapiens - Yuval Noah Harari.pdf", pages=10)
    reader = Reader(start_app())
    reader.read("Kim", 3)
    mark_finished(reader.client, reader.ids["Shogun"])
    return reader.client


def test_the_status_filter_shows_only_books_with_that_reading_status(library, start_app):
    client = client_with_one_book_per_status(library, start_app)

    assert titles(client, status="reading") == ["Kim"]
    assert titles(client, status="finished") == ["Shogun"]
    assert titles(client, status="not_started") == ["Sapiens"]
    assert titles(client) == ["Kim", "Sapiens", "Shogun"]


def test_the_status_filter_combines_with_a_category_and_a_search(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=10)
    library.pdf("Fiction/Plain Tales from the Hills - Rudyard Kipling.pdf", pages=10)
    library.pdf("Non-fiction/Something of Myself - Rudyard Kipling.pdf", pages=10)
    library.pdf("Fiction/Shogun - James Clavell.pdf", pages=10)
    reader = Reader(start_app())
    for title in ("Kim", "Something of Myself", "Shogun"):
        reader.read(title, 2)
    client = reader.client

    assert titles(client, status="reading", category="Fiction") == ["Kim", "Shogun"]
    assert titles(client, status="reading", search="kipling") == ["Kim", "Something of Myself"]
    assert titles(client, status="reading", category="Fiction", search="kipling") == ["Kim"]
    assert titles(client, status="not_started", search="kipling") == ["Plain Tales from the Hills"]


def test_the_status_filter_leaves_the_total_and_the_category_counts_alone(library, start_app):
    client = client_with_one_book_per_status(library, start_app)

    listing = client.get("/api/books", params={"status": "finished"}).json()
    assert (len(listing["books"]), listing["total"]) == (1, 3)
    assert client.get("/api/categories").json() == {
        "categories": [{"name": "Fiction", "count": 2}, {"name": "Non-fiction", "count": 1}],
        "total": 3,
    }


def test_an_unknown_status_is_refused(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()

    assert client.get("/api/books", params={"status": "started"}).status_code == 422


# Seeding Finished from Read Folders (#37)


def test_a_book_in_a_read_folder_starts_out_finished(library, start_app):
    library.pdf("Fiction/Read/Kim - Rudyard Kipling.pdf")
    library.pdf("Fiction/Shogun - James Clavell.pdf")

    assert statuses(start_app()) == {"Kim": "finished", "Shogun": "not_started"}


def test_a_read_folder_is_any_folder_named_read_and_only_that(library, start_app):
    library.pdf("Fiction/Game of Thrones/Read/A Game of Thrones - George R R Martin.pdf")
    library.pdf("Non-fiction/READ/Sapiens - Yuval Noah Harari.pdf")
    library.pdf("Read/Loose Book.pdf")  # a top-level Read: a Category, and a Read Folder
    library.pdf("Non-fiction/Reader's Digest/Best of 1999.pdf")
    library.pdf("Fiction/Ready Player One - Ernest Cline.pdf")

    assert statuses(start_app()) == {
        "A Game of Thrones": "finished",
        "Sapiens": "finished",
        "Loose Book": "finished",
        "Best of 1999": "not_started",
        "Ready Player One": "not_started",
    }


def test_a_book_with_one_copy_in_a_read_folder_is_finished(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.copy("Fiction/Kim.pdf", "Fiction/Read/Kim.pdf")

    assert statuses(start_app()) == {"Kim": "finished"}


def test_a_book_moved_into_a_read_folder_is_finished_after_the_next_scan(library, start_app):
    kim = library.pdf("Fiction/Kim.pdf")
    client = start_app()
    assert statuses(client) == {"Kim": "not_started"}

    (library.root / "Fiction/Read").mkdir()
    kim.rename(library.root / "Fiction/Read/Kim.pdf")
    rescan(client)

    assert statuses(client) == {"Kim": "finished"}


def test_a_seeded_book_once_unmarked_stays_unmarked(library, start_app):
    library.pdf("Fiction/Read/Kim.pdf")
    client = start_app()
    unmark_finished(client, Reader(client).ids["Kim"])

    rescan(client)
    assert statuses(client) == {"Kim": "not_started"}
    assert statuses(start_app()) == {"Kim": "not_started"}


def test_a_book_unmarked_by_hand_then_moved_into_a_read_folder_stays_unmarked(library, start_app):
    kim = library.pdf("Fiction/Kim.pdf")
    client = start_app()
    kim_id = Reader(client).ids["Kim"]
    mark_finished(client, kim_id)
    unmark_finished(client, kim_id)

    (library.root / "Fiction/Read").mkdir()
    kim.rename(library.root / "Fiction/Read/Kim.pdf")
    rescan(client)

    assert statuses(client) == {"Kim": "not_started"}


def test_moving_a_book_out_of_a_read_folder_leaves_it_finished(library, start_app):
    kim = library.pdf("Fiction/Read/Kim.pdf")
    client = start_app()

    kim.rename(library.root / "Fiction/Kim.pdf")
    rescan(client)

    assert statuses(client) == {"Kim": "finished"}


def test_a_file_replaced_in_a_read_folder_keeps_the_reader_s_unmarking(library, start_app):
    library.pdf("Fiction/Read/Kim.pdf", pages=10, text="a poor scan")
    client = start_app()
    unmark_finished(client, Reader(client).ids["Kim"])

    library.pdf("Fiction/Read/Kim.pdf", pages=12, text="a better scan")

    assert statuses(start_app()) == {"Kim": "not_started"}


def test_a_book_put_back_into_a_read_folder_by_undo_is_finished_at_once(library, config, start_app):
    """A Book deleted from a Read Folder before Read Folders were seeded, and put back by
    Undo after: no Scan runs, yet the Shelf shows it with its mark. Builds a Reader State
    as Phase 2 left it (migrations 1 to 7), with that move recorded, since no API makes
    one; what it shows is checked through the API."""
    import os
    import sqlite3

    from reader.fingerprint import book_id
    from reader.store import MIGRATIONS

    moved = library.pdf("Deleted/Kim.pdf", pages=10)
    size, mtime_ns = moved.stat().st_size, moved.stat().st_mtime_ns
    config.reader_state_dir.mkdir()
    db = sqlite3.connect(config.reader_state_dir / "reader.db")
    for version, script in enumerate(MIGRATIONS[:7], start=1):
        db.executescript(f"BEGIN; {script} PRAGMA user_version = {version}; COMMIT;")
    db.execute("INSERT INTO books (book_id, format) VALUES (?, 'pdf')", (book_id(moved),))
    db.execute(
        "INSERT INTO move_actions (book_id, folder, moved_at) VALUES (?, 'Deleted', '2026-12-10T10:00:00.000+00:00')",
        (book_id(moved),),
    )
    db.execute(
        "INSERT INTO moved_files VALUES (1, 'Fiction/Read/Kim.pdf', 'Deleted/Kim.pdf', ?, ?)", (size, mtime_ns)
    )
    db.commit()
    db.close()
    client = start_app()
    assert statuses(client) == {}

    assert client.post("/api/moves/1/undo").status_code == 200

    assert os.path.isfile(library.root / "Fiction/Read/Kim.pdf")
    assert statuses(client) == {"Kim": "finished"}
