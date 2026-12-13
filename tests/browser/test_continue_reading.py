"""The Continue Reading row above the Shelf."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    close_book,
    continue_card,
    continue_reading,
    open_book,
    reader_tab,
    show_shelf,
)
from tests.browser.reader_ui import viewer_eval
from tests.browser.test_reading_position import PAGE_TOP_ON_SCREEN, scroll_to, wait_until_page_top_is


def test_a_card_says_where_and_resumes_the_book_exactly_there(page: Page, library, serve):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf", pages=20, text="Kim")
    library.pdf("Fiction/Shogun.pdf", pages=20, text="Shogun")
    page.goto(serve())
    open_book(page, "Kim")
    scroll_to(page, 3, 0.5)  # saved at once
    page.wait_for_timeout(300)
    scroll_to(page, 7, 0.4)  # within 2 s of that save, so not sent yet
    page.wait_for_timeout(200)
    page_7_top = viewer_eval(page, PAGE_TOP_ON_SCREEN, 7)

    show_shelf(page)

    card = continue_card(page, "Kim")
    expect(card).to_contain_text("Page 7 of 20")
    expect(continue_card(page, "Shogun")).to_have_count(0)
    close_book(page, "Kim")  # so the card has to open it afresh
    card.click()
    expect(reader_tab(page, "Kim")).to_have_attribute("aria-selected", "true")
    wait_until_page_top_is(page, 7, page_7_top)


def test_the_row_is_hidden_until_a_book_is_started(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=20, text="Kim")
    page.goto(serve())
    expect(page.locator("#books .book")).to_have_count(1)
    expect(continue_reading(page)).to_be_hidden()

    open_book(page, "Kim")
    show_shelf(page)
    page.wait_for_timeout(500)
    expect(continue_reading(page)).to_be_hidden()

    page.reload()
    expect(page.locator("#books .book")).to_have_count(1)
    expect(continue_reading(page)).to_be_hidden()


def hold_position_saves(page: Page) -> list:
    """From now on, Reading Position saves wait here until the test lets them go."""
    held = []
    page.route(
        "**/position",
        lambda route: held.append(route) if route.request.method != "GET" else route.fallback(),
    )
    return held


def let_go(held: list) -> None:
    for route in held:
        route.continue_()


def minute_passes(page: Page, clock) -> None:
    page.clock.fast_forward("01:05")
    clock.advance(seconds=65)


def started_titles(page: Page, base_url: str) -> list[str]:
    return [entry["title"] for entry in page.request.get(f"{base_url}/api/continue-reading").json()["books"]]


def test_a_book_read_on_page_1_for_a_minute_joins_the_row(page: Page, library, serve, clock):
    library.pdf("Fiction/Kim.pdf", pages=20, text="Kim")
    page.clock.install()
    page.goto(serve(clock))
    open_book(page, "Kim")
    scroll_to(page, 1, 0.3)  # reading down page 1, then staying put
    page.wait_for_timeout(300)

    minute_passes(page, clock)
    show_shelf(page)

    expect(continue_card(page, "Kim")).to_contain_text("Page 1 of 20")


def test_closing_a_book_read_for_a_minute_on_page_1_starts_it(page: Page, library, serve, clock):
    library.pdf("Fiction/Kim.pdf", pages=20, text="Kim")
    page.clock.install()
    base_url = serve(clock)
    page.goto(base_url)
    open_book(page, "Kim")
    scroll_to(page, 1, 0.3)
    page.wait_for_timeout(300)
    minute_passes(page, clock)
    held = hold_position_saves(page)

    close_book(page, "Kim")  # its last save is held up; the tab set must wait for it
    page.wait_for_timeout(500)
    let_go(held)

    for _ in range(60):
        if started_titles(page, base_url) == ["Kim"]:
            return
        page.wait_for_timeout(50)
    assert started_titles(page, base_url) == ["Kim"]


def test_the_row_includes_what_was_saved_when_the_window_was_hidden(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=20, text="Kim")
    page.goto(serve())
    open_book(page, "Kim")
    scroll_to(page, 3, 0.5)  # saved at once
    page.wait_for_timeout(300)
    scroll_to(page, 7, 0.4)  # held back by the 2 s between saves
    page.wait_for_timeout(200)
    held = hold_position_saves(page)

    for state in ("hidden", "visible"):  # minimised, then back
        page.evaluate(
            """state => {
                Object.defineProperty(document, "visibilityState", { value: state, configurable: true });
                document.dispatchEvent(new Event("visibilitychange"));
            }""",
            state,
        )
    show_shelf(page)
    page.wait_for_timeout(300)
    let_go(held)

    expect(continue_card(page, "Kim")).to_contain_text("Page 7 of 20")


def test_a_save_that_never_returns_does_not_stop_the_row_refreshing(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=20, text="Kim")
    page.goto(serve())
    open_book(page, "Kim")
    scroll_to(page, 3, 0.5)
    page.wait_for_timeout(2500)  # saved, and the 2 s between saves are over
    hold_position_saves(page)  # never let go
    scroll_to(page, 5, 0.5)

    show_shelf(page)

    expect(continue_card(page, "Kim")).to_contain_text("Page 3 of 20", timeout=8000)


def test_clicking_the_shelf_while_tabs_load_keeps_the_saved_tabs(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=5, text="Kim")
    library.pdf("Fiction/Shogun.pdf", pages=5, text="Shogun")
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    open_book(page, "Shogun")
    page.wait_for_timeout(500)
    saved = page.request.get(f"{base_url}/api/reader-tabs").json()
    assert len(saved["book_ids"]) == 2
    held = []
    page.route("**/api/reader-tabs", lambda route: held.append(route) if route.request.method == "GET" else route.fallback())
    page.reload()
    page.wait_for_timeout(300)

    page.get_by_role("tab", name="Shelf", exact=True).click()
    page.wait_for_timeout(300)
    held[0].continue_()

    expect(reader_tab(page, "Shogun")).to_have_attribute("aria-selected", "true")
    page.wait_for_timeout(500)
    assert page.request.get(f"{base_url}/api/reader-tabs").json() == saved
