"""Continue Reading: the Books actually started, most recently read first."""

import itertools

from tests.test_shelf import shelf

_sequence = itertools.count(1)


class Reader:
    """Drives the API as the reader's UI does: tabs, then Reading Position saves."""

    def __init__(self, client):
        self.client = client
        self.ids = {title: book["book_id"] for title, book in shelf(client).items()}
        self.open: list[str] = []

    def open_book(self, title: str) -> None:
        if title not in self.open:
            self.open.append(title)
        self._save_tabs(active=title)

    def close_book(self, title: str) -> None:
        self.open.remove(title)
        self._save_tabs(active=self.open[-1] if self.open else None)

    def save_tabs_again(self) -> None:
        self._save_tabs(active=self.open[-1] if self.open else None)

    def read(self, title: str, page: int, scroll_ratio: float = 0.0) -> None:
        response = self.client.put(
            f"/api/books/{self.ids[title]}/position",
            json={
                "format": "pdf",
                "locator": {"type": "page", "value": page},
                "zoom": "auto",
                "scroll_ratio": scroll_ratio,
                "writer": "reader-1",
                "sequence": next(_sequence),
            },
        )
        assert response.status_code == 204

    def continue_reading(self) -> list[str]:
        return [entry["title"] for entry in self.client.get("/api/continue-reading").json()["books"]]

    def _save_tabs(self, active: str | None) -> None:
        response = self.client.put(
            "/api/reader-tabs",
            json={
                "book_ids": [self.ids[title] for title in self.open],
                "active": self.ids[active] if active else None,
                "writer": "reader-1",
                "sequence": next(_sequence),
            },
        )
        assert response.status_code == 204


def test_a_book_glanced_at_on_page_1_is_not_continue_reading(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app(clock))

    reader.open_book("Kim")
    clock.advance(seconds=20)
    reader.read("Kim", 1, scroll_ratio=0.3)
    reader.close_book("Kim")

    assert reader.continue_reading() == []


def test_a_book_moved_to_page_2_is_continue_reading(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app(clock))

    reader.open_book("Kim")
    reader.read("Kim", 2)

    assert reader.continue_reading() == ["Kim"]


def test_a_book_read_on_page_1_for_a_minute_is_continue_reading(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Shogun.pdf", pages=10)
    reader = Reader(start_app(clock))
    reader.open_book("Kim")
    reader.open_book("Shogun")

    clock.advance(seconds=59)
    reader.read("Shogun", 1, scroll_ratio=0.5)
    clock.advance(seconds=1)
    reader.read("Kim", 1, scroll_ratio=0.5)

    assert reader.continue_reading() == ["Kim"]


def test_saving_the_same_tabs_again_does_not_restart_the_minute(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Shogun.pdf", pages=10)
    reader = Reader(start_app(clock))
    reader.open_book("Kim")
    clock.advance(seconds=40)
    reader.open_book("Shogun")  # the whole set is saved again, Kim still in it
    reader.save_tabs_again()

    clock.advance(seconds=20)
    reader.read("Kim", 1, scroll_ratio=0.5)

    assert reader.continue_reading() == ["Kim"]


def test_closing_and_reopening_a_tab_restarts_the_minute(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app(clock))
    reader.open_book("Kim")
    clock.advance(seconds=50)
    reader.close_book("Kim")
    reader.open_book("Kim")

    clock.advance(seconds=30)
    reader.read("Kim", 1, scroll_ratio=0.5)

    assert reader.continue_reading() == []


def test_started_stays_set_after_going_back_to_page_1(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=10)
    reader = Reader(start_app(clock))
    reader.open_book("Kim")
    reader.read("Kim", 3)

    reader.read("Kim", 1)
    reader.close_book("Kim")

    assert reader.continue_reading() == ["Kim"]


def test_most_recently_read_first_and_at_most_12(library, start_app, clock):
    titles = [f"Book {number:02}" for number in range(1, 15)]
    for title in titles:
        library.pdf(f"Fiction/{title}.pdf", pages=5)
    reader = Reader(start_app(clock))
    for title in titles:
        clock.advance(seconds=5)
        reader.read(title, 2)
    clock.advance(seconds=5)
    reader.read("Book 03", 4)  # read again most recently

    assert reader.continue_reading() == ["Book 03"] + [f"Book {n:02}" for n in range(14, 3, -1)]


def test_a_missing_book_drops_out_and_frees_its_place(library, start_app, clock, tmp_path):
    titles = [f"Book {number:02}" for number in range(1, 14)]
    for title in titles:
        library.pdf(f"Fiction/{title}.pdf", pages=5)
    reader = Reader(start_app(clock))
    for title in titles:
        clock.advance(seconds=5)
        reader.read(title, 2)

    (library.root / "Fiction/Book 13.pdf").rename(tmp_path / "Book 13.pdf")

    assert Reader(start_app(clock)).continue_reading() == [f"Book {n:02}" for n in range(12, 0, -1)]


def test_each_entry_says_which_page_of_how_many(library, start_app, clock):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf", pages=10)
    reader = Reader(start_app(clock))
    reader.read("Kim", 7, scroll_ratio=0.25)

    [entry] = reader.client.get("/api/continue-reading").json()["books"]

    assert (entry["title"], entry["author"], entry["page_count"]) == ("Kim", "Rudyard Kipling", 10)
    assert entry["position"]["locator"] == {"type": "page", "value": 7}
    assert entry["cover_url"] == f"/api/books/{entry['book_id']}/cover"
