"""Books that share a Title and Author: finding them, comparing them, and moving the
unwanted copy to the Library Root's Duplicates folder (#23, ADR 0006)."""

from tests.conftest import rescan
from tests.test_continue_reading import Reader


def sets(client) -> list[tuple[str, str | None, list[str]]]:
    """Each set as (Title, Author, the page counts of its Books). A set is named as one of
    its Books is, so the case of its name depends on which."""
    response = client.get("/api/duplicates")
    assert response.status_code == 200, response.text
    return [
        (found["title"].lower(), found["author"] and found["author"].lower(), sorted(b["page_count"] for b in found["books"]))
        for found in response.json()["sets"]
    ]


def test_books_sharing_a_title_and_author_form_a_set(library, start_app):
    library.pdf("Non-fiction/The God Delusion - Richard Dawkins.pdf", pages=3)
    library.pdf("Non-fiction/Religion/the god delusion - RICHARD DAWKINS (2).pdf", pages=4)
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=2)
    library.pdf("Fiction/Kim - Someone Else.pdf", pages=5)
    library.pdf("Fiction/Loose Notes.pdf", pages=1, text="one")
    library.pdf("Uncategorized Notes/Loose Notes.pdf", pages=2, text="two")
    library.pdf("Fiction/Shogun - James Clavell.pdf")
    library.copy("Fiction/Shogun - James Clavell.pdf", "Classics/Shogun - James Clavell.pdf")  # one Book

    assert sets(start_app()) == [
        ("loose notes", None, [1, 2]),
        ("the god delusion", "richard dawkins", [3, 4]),
    ]


def book_ids(client) -> dict[str, str]:
    """Each Book's ID, by its first Book File's name."""
    return {
        book["title"] + (f" - {book['author']}" if book["author"] else ""): book["book_id"]
        for book in client.get("/api/books").json()["books"]
    }


def facts(client, book_id: str) -> dict:
    response = client.get(f"/api/books/{book_id}/facts")
    assert response.status_code == 200, response.text
    return response.json()


def test_the_facts_of_a_text_pdf(library, start_app):
    path = library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3, text="Kim\nby Kipling", bookmarks=2)
    client = start_app()

    assert facts(client, book_ids(client)["Kim - Rudyard Kipling"]) == {
        "unreadable": False,
        "size": path.stat().st_size,
        "page_count": 3,
        "kind": "text",
        "scan_dpi": None,
        "text_chars": 3 * len("KimbyKipling-page1"),  # what each page says, without spaces
        "bookmarks": 2,
    }


def test_the_facts_of_a_scan(library, start_app):
    path = library.scanned_pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=2, dpi=72)
    client = start_app()

    assert facts(client, book_ids(client)["Kim - Rudyard Kipling"]) == {
        "unreadable": False,
        "size": path.stat().st_size,
        "page_count": 2,
        "kind": "scan",
        "scan_dpi": 72,
        "text_chars": 0,
        "bookmarks": 0,
    }


def test_a_scan_with_an_ocr_text_layer_is_still_a_scan(library, start_app):
    library.scanned_pdf("Fiction/Kim.pdf", pages=2, dpi=167, ocr_text="Kim")
    client = start_app()

    found = facts(client, book_ids(client)["Kim"])
    assert (found["kind"], found["scan_dpi"], found["text_chars"]) == ("scan", 167, 6)


def test_an_unreadable_book_has_no_facts_but_says_so(library, start_app):
    library.pdf("Fiction/Kim.pdf", password="secret")
    client = start_app()

    found = facts(client, book_ids(client)["Kim"])
    assert found["unreadable"] is True
    assert found["page_count"] is None and found["kind"] is None


def test_a_text_pdf_is_suggested_over_a_scan(library, start_app):
    library.pdf("Fiction/The Stranger - Albert Camus.pdf", pages=10)
    library.scanned_pdf("Fiction/Scans/The Stranger - Albert Camus.pdf", pages=10, dpi=300)
    client = start_app()
    text_pdf, scan = [book["book_id"] for book in client.get("/api/duplicates").json()["sets"][0]["books"]]
    if facts(client, text_pdf)["kind"] == "scan":
        text_pdf, scan = scan, text_pdf

    response = client.get("/api/duplicates/suggestion", params={"book_id": [scan, text_pdf]})

    assert response.json()["keep"] == text_pdf
    assert "text" in response.json()["reason"]


def test_a_sharper_scan_is_suggested_over_a_blurrier_one(library, start_app):
    library.scanned_pdf("Non-fiction/How to Talk.pdf", pages=4, dpi=72)
    library.scanned_pdf("Non-fiction/How to Talk (2).pdf", pages=4, dpi=167)
    client = start_app()
    ids = [book["book_id"] for book in client.get("/api/duplicates").json()["sets"][0]["books"]]
    sharper = next(book_id for book_id in ids if facts(client, book_id)["scan_dpi"] == 167)

    response = client.get("/api/duplicates/suggestion", params={"book_id": ids})

    assert response.json()["keep"] == sharper
    assert "167 dpi" in response.json()["reason"]


def test_more_bookmarks_win_when_all_else_is_equal(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=5, text="a copy", bookmarks=0)
    library.pdf("Fiction/Kim (2).pdf", pages=5, text="b copy", bookmarks=12)
    client = start_app()
    ids = [book["book_id"] for book in client.get("/api/duplicates").json()["sets"][0]["books"]]
    bookmarked = next(book_id for book_id in ids if facts(client, book_id)["bookmarks"] == 12)

    response = client.get("/api/duplicates/suggestion", params={"book_id": ids})

    assert response.json()["keep"] == bookmarked
    assert "bookmarks" in response.json()["reason"]


def test_page_counts_that_differ_a_lot_say_look_at_both(library, start_app):
    library.pdf("Non-fiction/The God Delusion.pdf", pages=20, bookmarks=5)
    library.pdf("Non-fiction/Editions/The God Delusion.pdf", pages=25)
    client = start_app()
    ids = [book["book_id"] for book in client.get("/api/duplicates").json()["sets"][0]["books"]]

    response = client.get("/api/duplicates/suggestion", params={"book_id": ids})

    assert response.json()["keep"] is None
    assert response.json()["reason"].startswith("Look at both")


def test_text_amounts_that_differ_a_lot_say_look_at_both(library, start_app):
    library.pdf("Non-fiction/Sapiens.pdf", pages=5, text="Sapiens")
    library.pdf("Non-fiction/Sapiens (2).pdf", pages=5, text="Sapiens\nwith notes and an index", bookmarks=3)
    client = start_app()
    ids = [book["book_id"] for book in client.get("/api/duplicates").json()["sets"][0]["books"]]

    response = client.get("/api/duplicates/suggestion", params={"book_id": ids})

    assert response.json()["keep"] is None
    assert response.json()["reason"].startswith("Look at both")


def test_copies_alike_in_every_way_suggest_neither(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=5, text="a copy")
    library.pdf("Fiction/Kim (2).pdf", pages=5, text="b copy")
    client = start_app()
    ids = [book["book_id"] for book in client.get("/api/duplicates").json()["sets"][0]["books"]]

    response = client.get("/api/duplicates/suggestion", params={"book_id": ids})

    assert response.json()["keep"] is None
    assert "either" in response.json()["reason"]


class Pair:
    """Two editions of Kim, the "old" one (5 pages) and the "new" one (5 pages, other
    words), as the reader sees them."""

    def __init__(self, library, start_app, clock):
        library.pdf("Fiction/Kim.pdf", pages=5, text="old edition")
        library.pdf("Fiction/Kipling/Kim.pdf", pages=5, text="new edition")
        self.library = library
        self.client = start_app(clock=clock)
        books = self.client.get("/api/duplicates").json()["sets"][0]["books"]
        paths = {book["book_id"]: self.client.get(f"/api/books/{book['book_id']}/deletion").json() for book in books}
        self.old = next(b for b, plan in paths.items() if plan["moves"][0]["from"] == "Fiction/Kim.pdf")
        self.new = next(b for b in paths if b != self.old)
        self.reader = Reader(self.client)

    def read(self, book_id: str, page: int) -> None:
        self.reader.ids["this"] = book_id
        self.reader.read("this", page=page)

    def offer(self, book_id: str) -> dict:
        response = self.client.get(f"/api/books/{book_id}/set-aside")
        assert response.status_code == 200, response.text
        return response.json()

    def set_aside(self, book_id: str, carry_over_to: str | None = None):
        sources = [move["from"] for move in self.offer(book_id)["moves"]]
        return self.client.post(
            f"/api/books/{book_id}/set-aside", json={"from": sources, "carry_over_to": carry_over_to}
        )

    def position(self, book_id: str) -> dict | None:
        return self.client.get(f"/api/books/{book_id}/position").json()["position"]


def test_moving_a_copy_out_puts_it_in_duplicates_and_undo_brings_it_back(library, start_app, clock):
    pair = Pair(library, start_app, clock)
    assert pair.offer(pair.old)["moves"] == [{"from": "Fiction/Kim.pdf", "to": "Duplicates/Kim.pdf"}]

    response = pair.set_aside(pair.old)

    assert response.status_code == 200, response.text
    assert (library.root / "Duplicates/Kim.pdf").is_file() and not (library.root / "Fiction/Kim.pdf").exists()
    assert [book["book_id"] for book in pair.client.get("/api/books").json()["books"]] == [pair.new]
    assert pair.client.get("/api/duplicates").json()["sets"] == []
    move = response.json()["move"]
    assert move["folder"] == "Duplicates"
    assert pair.client.post(f"/api/moves/{move['action_id']}/undo").status_code == 200
    assert (library.root / "Fiction/Kim.pdf").is_file()
    assert len(pair.client.get("/api/duplicates").json()["sets"]) == 1


def test_a_book_in_no_set_cannot_be_moved_to_duplicates(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    kim = client.get("/api/books").json()["books"][0]["book_id"]

    response = client.get(f"/api/books/{kim}/set-aside")

    assert response.status_code == 409
    assert client.post(f"/api/books/{kim}/set-aside", json={"from": ["Fiction/Kim.pdf"]}).status_code == 409
    assert (library.root / "Fiction/Kim.pdf").is_file()


def test_the_place_is_offered_to_an_unstarted_copy_and_carried_over_only_when_asked(library, start_app, clock):
    pair = Pair(library, start_app, clock)
    pair.read(pair.old, page=4)

    assert pair.offer(pair.old)["carry_over"] == {"book_id": pair.new, "locator": {"type": "page", "value": 4}}
    assert pair.set_aside(pair.old).status_code == 200  # not asked

    assert pair.position(pair.new) is None
    assert pair.position(pair.old)["locator"]["value"] == 4  # kept, as for every Missing Book


def test_a_carried_over_place_is_the_same_page_from_the_top(library, start_app, clock):
    pair = Pair(library, start_app, clock)
    pair.read(pair.old, page=4)

    assert pair.set_aside(pair.old, carry_over_to=pair.new).status_code == 200

    carried = pair.position(pair.new)
    assert (carried["locator"], carried["zoom"], carried["scroll_ratio"]) == ({"type": "page", "value": 4}, "auto", 0)
    assert [entry["book_id"] for entry in pair.client.get("/api/continue-reading").json()["books"]] == [pair.new]


def test_no_place_is_offered_when_the_kept_copy_was_started_or_the_moved_one_was_not(library, start_app, clock):
    pair = Pair(library, start_app, clock)
    assert pair.offer(pair.old)["carry_over"] is None  # neither started

    pair.read(pair.old, page=4)
    pair.read(pair.new, page=2)

    assert pair.offer(pair.old)["carry_over"] is None
    response = pair.set_aside(pair.old, carry_over_to=pair.new)
    assert response.status_code == 409
    assert (library.root / "Fiction/Kim.pdf").is_file()
    assert pair.position(pair.new)["locator"]["value"] == 2


def test_no_place_is_offered_when_more_than_one_copy_would_be_left(library, start_app, clock):
    pair = Pair(library, start_app, clock)
    library.pdf("Classics/Kim.pdf", pages=5, text="third edition")
    rescan(pair.client)
    pair.read(pair.old, page=4)

    assert pair.offer(pair.old)["carry_over"] is None


def test_a_book_without_an_author_matches_on_title_alone(library, start_app):
    library.pdf("Fiction/Kim.pdf", pages=1)
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=2)
    library.pdf("Fiction/Kim - Someone Else.pdf", pages=3)
    library.pdf("Fiction/Shogun - James Clavell.pdf", pages=4)

    assert sets(start_app()) == [("kim", "rudyard kipling", [1, 2]), ("kim", "someone else", [1, 3])]


def test_text_amounts_that_differ_a_lot_say_look_at_both_even_beside_a_scan(library, start_app):
    library.pdf("Non-fiction/Sapiens.pdf", pages=5, text="Sapiens")
    library.pdf("Non-fiction/Sapiens (2).pdf", pages=5, text="Sapiens\nwith notes and an index", bookmarks=3)
    library.scanned_pdf("Non-fiction/Sapiens (3).pdf", pages=5, dpi=300)
    client = start_app()
    ids = [book["book_id"] for book in client.get("/api/duplicates").json()["sets"][0]["books"]]

    response = client.get("/api/duplicates/suggestion", params={"book_id": ids})

    assert response.json()["keep"] is None
    assert response.json()["reason"].startswith("Look at both")


def scan_facts(client) -> tuple[str, int | None]:
    found = facts(client, client.get("/api/books").json()["books"][0]["book_id"])
    return found["kind"], found["scan_dpi"]


def test_a_scan_stored_in_strips_is_a_scan(library, start_app):
    library.scanned_pdf("Fiction/Kim.pdf", pages=2, dpi=150, strips=4)

    assert scan_facts(start_app()) == ("scan", 150)


def test_a_layered_scan_has_the_resolution_of_its_sharpest_layer(library, start_app):
    library.scanned_pdf("Fiction/Kim.pdf", pages=2, dpi=300, background_dpi=75)

    assert scan_facts(start_app()) == ("scan", 300)


def test_a_scan_stored_on_its_side_has_its_true_resolution(library, start_app):
    library.scanned_pdf("Fiction/Kim.pdf", pages=2, dpi=200, rotated=True)

    assert scan_facts(start_app()) == ("scan", 200)


def test_undoing_the_move_keeps_the_place_carried_over(library, start_app, clock):
    pair = Pair(library, start_app, clock)
    pair.read(pair.old, page=4)
    move = pair.set_aside(pair.old, carry_over_to=pair.new).json()["move"]

    assert pair.client.post(f"/api/moves/{move['action_id']}/undo").status_code == 200

    assert pair.position(pair.new)["locator"]["value"] == 4
    assert pair.position(pair.old)["locator"]["value"] == 4
