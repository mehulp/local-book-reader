"""A Book's Reading Position follows me between the PC and the iPad (#61).

Two windows on one server: the test's own page is the PC's reader window, and an
emulated iPad is the other device. Last write wins, but only moving in a Book is a write,
and coming back to a Book shows the last write.
"""

from collections.abc import Callable

import pytest
from playwright.sync_api import Page

from tests.browser.reader_ui import (
    book_titled,
    close_book,
    hold_position_saves,
    let_go,
    open_book,
    reader_tab,
    viewer_eval,
)
from tests.browser.test_library_drive import come_back_to_the_window
from tests.browser.test_reading_position import record_saves, scroll_to

# The page at the top edge of the viewer, and how far down it the edge is (0 to 1).
WHERE_READING = """() => {
    const viewer = PDFViewerApplication.pdfViewer;
    if (!viewer.pagesCount) return null;
    const top = viewer.container.getBoundingClientRect().top;
    let number = 1;
    for (let index = 0; index < viewer.pagesCount; index++) {
        const div = viewer.getPageView(index).div;
        if (div.getBoundingClientRect().top + div.clientTop - top <= 0.5) number = index + 1;
        else break;
    }
    const div = viewer.getPageView(number - 1).div;
    const ratio = (top - div.getBoundingClientRect().top - div.clientTop) / div.clientHeight;
    return [number, Math.round(ratio * 100) / 100];
}"""


def where_reading(page: Page) -> tuple[int, float] | None:
    try:
        where = viewer_eval(page, WHERE_READING)
    except Exception:  # the viewer isn't ready yet
        return None
    return tuple(where) if where else None


def wait_for(page: Page, check: Callable[[], object]) -> bool:
    """Whether `check()` comes true within ten seconds."""
    for _ in range(200):
        if check():
            return True
        page.wait_for_timeout(50)
    return False


def wait_until_reading(page: Page, number: int, ratio: float | None = None) -> None:
    """Wait until the top edge of the viewer is on this page (and this far down it)."""

    def reading() -> bool:
        where = where_reading(page)
        return bool(where) and where[0] == number and (ratio is None or abs(where[1] - ratio) <= 0.02)

    assert wait_for(page, reading), f"reading {where_reading(page)}, wanted page {number} at {ratio}"


def still_reading(page: Page, number: int, ratio: float, after_ms: int = 1000) -> None:
    """Give a catch-up that shouldn't happen time to happen, then check it didn't."""
    page.wait_for_timeout(after_ms)
    wait_until_reading(page, number, ratio)


def saved_place(page: Page, base_url: str) -> dict:
    book = book_titled(page, base_url, "Kim")
    return page.request.get(f"{base_url}{book['position_url']}").json()["position"]


def read_to(page: Page, base_url: str, number: int, ratio: float) -> None:
    """Scroll there, and wait until the server has it."""
    scroll_to(page, number, ratio)

    def saved() -> bool:
        place = saved_place(page, base_url)
        return bool(place) and place["locator"]["value"] == number and abs(place["scroll_ratio"] - ratio) <= 0.01

    assert wait_for(page, saved), f"saved {saved_place(page, base_url)}, wanted page {number} at {ratio}"


@pytest.fixture
def books(library) -> None:
    library.pdf("Fiction/Kim.pdf", pages=50, text="Kim")
    library.pdf("Fiction/Shogun.pdf", pages=5, text="Shogun")


def shown_again(page: Page) -> None:
    come_back_to_the_window(page)


def window_focused(page: Page) -> None:
    page.evaluate("window.dispatchEvent(new Event('focus'))")


def viewer_focused(page: Page) -> None:
    """Back to the window by clicking straight into the Book: only the viewer is focused."""
    viewer_eval(page, "() => window.dispatchEvent(new Event('focus'))")


def tab_made_active(page: Page) -> None:
    """Away to another Book and back: Kim's viewer stays live meanwhile."""
    reader_tab(page, "Shogun").click()
    reader_tab(page, "Kim").click()


@pytest.mark.parametrize("come_back", [shown_again, window_focused, viewer_focused, tab_made_active])
def test_the_book_left_open_on_the_pc_moves_to_where_i_read_on_the_ipad(
    page: Page, ipad, books, serve, come_back: Callable[[Page], None]
):
    base_url = serve()
    page.goto(base_url)
    if come_back is tab_made_active:
        open_book(page, "Shogun")
    open_book(page, "Kim")
    read_to(page, base_url, 36, 0.1)
    pc_saves = record_saves(page)

    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    wait_until_reading(tablet, 36)
    read_to(tablet, base_url, 37, 0.5)
    come_back(page)

    wait_until_reading(page, 37, 0.5)
    page.wait_for_timeout(2500)  # past the 2 s between saves
    assert pc_saves == []  # catching up isn't a move
    assert saved_place(page, base_url)["locator"]["value"] == 37


def test_the_book_left_open_on_the_ipad_moves_to_where_i_read_on_the_pc(page: Page, ipad, books, serve):
    base_url = serve()
    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    read_to(tablet, base_url, 12, 0.2)

    page.goto(base_url)
    open_book(page, "Kim")
    wait_until_reading(page, 12)
    read_to(page, base_url, 20, 0.3)
    shown_again(tablet)  # back to Safari

    wait_until_reading(tablet, 20, 0.3)


def test_reopening_the_book_on_the_pc_opens_it_where_i_read_on_the_ipad(page: Page, ipad, books, serve):
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    read_to(page, base_url, 36, 0.1)
    close_book(page, "Kim")

    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    wait_until_reading(tablet, 36)
    read_to(tablet, base_url, 37, 0.5)
    open_book(page, "Kim")

    wait_until_reading(page, 37, 0.5)


def test_the_pc_open_a_minute_does_not_undo_where_i_read_on_the_ipad(page: Page, ipad, books, serve):
    base_url = serve()
    page.clock.install()
    page.goto(base_url)
    open_book(page, "Kim")
    read_to(page, base_url, 36, 0.1)

    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    wait_until_reading(tablet, 36)
    read_to(tablet, base_url, 37, 0.5)
    pc_saves = record_saves(page)
    page.clock.fast_forward("01:05")
    close_book(page, "Kim")  # its save marks Kim started, as it was open a minute

    assert wait_for(page, lambda: pc_saves)
    assert [save["moved"] for save in pc_saves] == [False]
    page.wait_for_timeout(300)
    place = saved_place(page, base_url)
    assert place["locator"]["value"] == 37 and abs(place["scroll_ratio"] - 0.5) <= 0.01


def test_coming_back_leaves_a_book_i_have_moved_in_since_the_ipad_saved(page: Page, ipad, books, serve):
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    read_to(page, base_url, 36, 0.1)
    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    wait_until_reading(tablet, 36)
    read_to(tablet, base_url, 37, 0.5)
    shown_again(page)
    wait_until_reading(page, 37, 0.5)

    held = hold_position_saves(page)  # the PC's next save hasn't reached the server yet
    scroll_to(page, 39, 0.2)
    page.wait_for_timeout(2500)  # sent, past the 2 s between saves, and held up
    shown_again(page)  # the server still has the iPad's 37, which the PC has already shown

    still_reading(page, 39, 0.2, after_ms=4000)  # past the 3 s a catch-up waits for the PC's save
    let_go(held)


def test_coming_back_leaves_a_book_moved_while_the_server_was_asked(page: Page, ipad, books, serve):
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    read_to(page, base_url, 36, 0.1)
    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    wait_until_reading(tablet, 36)
    read_to(tablet, base_url, 37, 0.5)

    asked = []
    page.route("**/position", lambda route: asked.append(route) if route.request.method == "GET" else route.fallback())
    shown_again(page)
    assert wait_for(page, lambda: asked)
    answer = asked[0].fetch()  # the iPad's 37, as the server has it now
    scroll_to(page, 39, 0.2)  # reading on while that answer is on its way
    page.wait_for_timeout(300)
    asked[0].fulfill(response=answer)

    still_reading(page, 39, 0.2)


def test_coming_back_to_the_book_i_moved_last_leaves_it_alone(page: Page, ipad, books, serve):
    base_url = serve()
    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    read_to(tablet, base_url, 12, 0.2)
    page.goto(base_url)
    open_book(page, "Kim")
    wait_until_reading(page, 12)
    read_to(page, base_url, 20, 0.3)

    held = hold_position_saves(page)
    scroll_to(page, 21, 0.4)
    page.wait_for_timeout(2500)  # sent, past the 2 s between saves, and held up
    shown_again(page)  # the server's newest is the PC's own 20

    still_reading(page, 21, 0.4)
    let_go(held)


def test_a_refit_on_the_pc_is_not_a_move(page: Page, ipad, books, serve):
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    read_to(page, base_url, 36, 0.1)
    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    wait_until_reading(tablet, 36)
    read_to(tablet, base_url, 37, 0.5)
    pc_saves = record_saves(page)

    page.set_viewport_size({"width": 1000, "height": 640})  # the PC's window resized: the viewer refits
    page.wait_for_timeout(2500)
    shown_again(page)

    wait_until_reading(page, 37, 0.5)
    assert pc_saves == []


def test_coming_back_waits_for_the_pcs_own_newer_save(page: Page, ipad, books, serve):
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    read_to(page, base_url, 36, 0.1)
    tablet = ipad()
    tablet.goto(base_url)
    open_book(tablet, "Kim")
    wait_until_reading(tablet, 36)
    read_to(tablet, base_url, 37, 0.5)  # not yet seen on the PC

    held = hold_position_saves(page)
    scroll_to(page, 39, 0.2)
    page.wait_for_timeout(2500)  # the PC's save of 39 is on its way, slowly
    shown_again(page)
    page.wait_for_timeout(1000)
    let_go(held)

    still_reading(page, 39, 0.2)
    assert saved_place(page, base_url)["locator"]["value"] == 39
