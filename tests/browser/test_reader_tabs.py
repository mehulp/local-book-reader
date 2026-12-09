"""Reader Tabs: several Books open in one window, and the same tabs on the next launch."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    ACTIVE_VIEWER,
    LIVE_VIEWERS,
    close_book,
    open_book,
    reader_tab,
    show_shelf,
    tab_titles,
)
from tests.browser.test_reading_position import (
    PAGE_TOP_ON_SCREEN,
    record_saves,
    scroll_to,
    viewer_eval,
    wait_for_save,
    wait_until_page_top_is,
)


def books(library, *titles: str, pages: int = 20) -> None:
    for title in titles:
        library.pdf(f"Fiction/{title}.pdf", pages=pages, text=title)


def read_to(page: Page, number: int, fraction: float) -> float:
    """Scroll the active Book to `fraction` down page `number`; return where that page's
    top then sits on screen."""
    scroll_to(page, number, fraction)
    page.wait_for_timeout(200)  # let the viewer take in the scroll
    return viewer_eval(page, PAGE_TOP_ON_SCREEN, number)


def wait_for_tab_set(page: Page, base_url: str, expected: dict) -> None:
    for _ in range(100):
        if page.request.get(f"{base_url}/api/reader-tabs").json() == expected:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"tab set never became {expected}")


def test_each_book_has_its_own_tab_and_keeps_its_own_place(page: Page, library, serve):
    books(library, "Kim", "Shogun", "Sapiens")
    page.goto(serve())

    open_book(page, "Kim")
    kim_top = read_to(page, 5, 0.3)
    open_book(page, "Shogun")
    shogun_top = read_to(page, 9, 0.5)
    open_book(page, "Sapiens")
    sapiens_top = read_to(page, 13, 0.7)

    assert tab_titles(page) == ["Shelf", "Kim", "Shogun", "Sapiens"]
    # Shogun's viewer stayed live, hidden; Kim's was discarded and is rebuilt; then
    # Shogun's is still live, and Sapiens's has been discarded in turn.
    for title, number, top in (
        ("Shogun", 9, shogun_top),
        ("Kim", 5, kim_top),
        ("Shogun", 9, shogun_top),
        ("Sapiens", 13, sapiens_top),
    ):
        reader_tab(page, title).click()
        expect(reader_tab(page, title)).to_have_attribute("aria-selected", "true")
        wait_until_page_top_is(page, number, top)


def test_opening_a_book_that_is_already_open_activates_its_tab(page: Page, library, serve):
    books(library, "Kim", "Shogun")
    page.goto(serve())
    open_book(page, "Kim")
    open_book(page, "Shogun")

    open_book(page, "Kim")

    assert tab_titles(page) == ["Shelf", "Kim", "Shogun"]
    expect(reader_tab(page, "Kim")).to_have_attribute("aria-selected", "true")
    expect(page.locator(ACTIVE_VIEWER)).to_have_attribute("title", "Kim: viewer")


def test_closing_a_tab_removes_it_and_saves_its_last_place(page: Page, library, serve):
    books(library, "Kim", "Shogun")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Shogun")
    open_book(page, "Kim")
    read_to(page, 3, 0.5)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 3)
    read_to(page, 6, 0.5)  # within 2 s of that save, so it would normally wait

    close_book(page, "Kim")

    page.wait_for_timeout(500)
    assert saves[-1]["locator"]["value"] == 6
    assert tab_titles(page) == ["Shelf", "Shogun"]
    expect(reader_tab(page, "Shogun")).to_have_attribute("aria-selected", "true")


def test_after_a_reload_the_same_tabs_come_back_with_only_the_active_one_loaded(
    page: Page, library, serve
):
    books(library, "Kim", "Shogun", "Sapiens")
    base_url = serve()
    page.goto(base_url)
    for title in ("Kim", "Shogun", "Sapiens"):
        open_book(page, title)
    reader_tab(page, "Shogun").click()
    book_ids = page.request.get(f"{base_url}/api/books").json()["books"]
    by_title = {book["title"]: book["book_id"] for book in book_ids}
    wait_for_tab_set(
        page,
        base_url,
        {"book_ids": [by_title["Kim"], by_title["Shogun"], by_title["Sapiens"]], "active": by_title["Shogun"]},
    )

    page.reload()

    expect(reader_tab(page, "Shogun")).to_have_attribute("aria-selected", "true")
    assert tab_titles(page) == ["Shelf", "Kim", "Shogun", "Sapiens"]
    expect(page.locator(LIVE_VIEWERS)).to_have_count(1)
    expect(page.locator(ACTIVE_VIEWER)).to_have_attribute("title", "Shogun: viewer")


def test_at_most_two_viewers_are_live_and_a_discarded_tab_reopens_at_its_place(
    page: Page, library, serve
):
    books(library, "Kim", "Shogun", "Sapiens", "Dune")
    page.goto(serve())
    open_book(page, "Kim")
    kim_top = read_to(page, 7, 0.4)

    for title in ("Shogun", "Sapiens", "Dune"):
        open_book(page, title)
        expect(page.locator(LIVE_VIEWERS)).to_have_count(2)
    show_shelf(page)
    expect(page.locator(LIVE_VIEWERS)).to_have_count(2)

    reader_tab(page, "Kim").click()

    expect(page.locator(LIVE_VIEWERS)).to_have_count(2)
    wait_until_page_top_is(page, 7, kim_top)


def test_books_in_the_background_keep_their_place_and_send_no_saves_on_resize(
    page: Page, library, serve
):
    books(library, "Kim", "Shogun")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Kim")
    open_book(page, "Shogun").locator("#scaleSelect").select_option("page-width")
    shogun_top = read_to(page, 9, 0.5)
    page.wait_for_timeout(2500)  # let any throttled save go out
    show_shelf(page)
    saves.clear()

    page.set_viewport_size({"width": 900, "height": 700})
    page.wait_for_timeout(1000)
    page.set_viewport_size({"width": 1280, "height": 720})
    page.wait_for_timeout(2500)

    assert saves == []
    reader_tab(page, "Shogun").click()
    wait_until_page_top_is(page, 9, shogun_top)
