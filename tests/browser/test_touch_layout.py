"""The reader by touch on an iPad (#49): no action hidden behind hover, touch targets big
enough to tap, a Shelf that fits portrait and landscape, a Reader Tabs strip that scrolls,
and a Bookmarks panel that slides over the viewer in portrait. Played by Chromium with an
iPad's screen, touch and no hover; Safari itself is checked by hand (#53). On the PC,
nothing changes."""

from collections.abc import Callable

import pytest
from playwright.sync_api import Browser, Locator, Page, Playwright, expect

from tests.browser.reader_ui import (
    bookmark_rows,
    bookmarks_panel,
    continue_card,
    open_book,
    open_bookmarks_panel,
    save_reading_position,
    shelf_card,
    show_shelf,
)

PORTRAIT = {"width": 820, "height": 1180}  # an iPad Air's screen, in CSS pixels
LANDSCAPE = {"width": 1180, "height": 820}
TOUCH_TARGET = 44  # CSS pixels, Apple's minimum
LONG_TITLES = [
    ("Fiction/The Remarkable and Exceedingly Long Adventures of Huckleberry Finn - Mark Twain.pdf"),
    ("Fiction/Read/Kim - Rudyard Kipling.pdf"),
    ("Non-fiction/Shivaji and His Times, with a Very Long Subtitle Indeed - Jadunath Sarkar.pdf"),
    ("Non-fiction/A History of the Peloponnesian War in Eight Books - Thucydides and Richard Crawley.pdf"),
    ("Poetry/Collected Poems.pdf"),
    ("Uncategorised Book With A Name That Goes On And On Without Any Author At All.pdf"),
]


@pytest.fixture
def ipad(browser: Browser, playwright: Playwright) -> Callable[..., Page]:
    """A page as on an iPad: its screen size, touch, and no hover."""
    device = {key: value for key, value in playwright.devices["iPad (gen 7)"].items() if key != "default_browser_type"}
    contexts = []

    def open_page(viewport: dict = PORTRAIT) -> Page:
        context = browser.new_context(**{**device, "viewport": viewport, "screen": viewport})
        contexts.append(context)
        return context.new_page()

    yield open_page
    for context in contexts:
        context.close()


def shelf_item(page: Page, title: str) -> Locator:
    """A Book's card with its actions beside it."""
    return page.locator("#books .shelf-book").filter(has=page.get_by_role("button", name=title, exact=False))


def opacity(element: Locator) -> float:
    return float(element.evaluate("element => getComputedStyle(element).opacity"))


def assert_tappable(element: Locator) -> None:
    """Shown without hover, and at least a fingertip in each direction."""
    expect(element).to_be_visible()
    assert opacity(element) == 1, "hidden until hovered"
    box = element.bounding_box()
    assert box["width"] >= TOUCH_TARGET and box["height"] >= TOUCH_TARGET, box


def no_sideways_scroll(page: Page) -> None:
    widths = page.evaluate(
        """() => ({
            page: [document.documentElement.scrollWidth, document.documentElement.clientWidth],
            shelf: [document.getElementById("shelf").scrollWidth, document.getElementById("shelf").clientWidth],
        })"""
    )
    for name, (scroll_width, client_width) in widths.items():
        assert scroll_width <= client_width, f"the {name} scrolls sideways: {scroll_width} > {client_width}"


def start(page: Page, base_url: str, title: str) -> None:
    """Put the Book in Continue Reading."""
    book = next(book for book in page.request.get(f"{base_url}/api/books").json()["books"] if book["title"] == title)
    save_reading_position(page, base_url, book, 2)


def test_mark_as_finished_and_delete_need_no_hover_and_are_big_enough_to_tap(ipad, library, serve):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    base_url = serve()
    page = ipad()
    start(page, base_url, "Kim")
    page.goto(base_url)

    card = shelf_item(page, "Kim")
    assert_tappable(card.get_by_role("button", name="Mark as Finished: Kim"))
    assert_tappable(card.get_by_role("button", name="Delete Kim"))
    assert_tappable(continue_card(page, "Kim").locator("..").get_by_role("button", name="Mark as Finished: Kim"))

    page.get_by_role("button", name="List", exact=True).tap()
    row = page.get_by_role("table", name="Shelf").get_by_role("row").filter(has_text="Kim")
    assert_tappable(row.get_by_role("button", name="Mark as Finished: Kim"))
    assert_tappable(row.get_by_role("button", name="Delete Kim"))

    row.get_by_role("button", name="Mark as Finished: Kim").tap()
    expect(row.get_by_role("button", name="Mark as not Finished: Kim")).to_be_visible()


def test_a_bookmarks_edit_and_delete_need_no_hover(ipad, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=5)
    base_url = serve()
    page = ipad()
    kim = page.request.get(f"{base_url}/api/books").json()["books"][0]
    body = {"format": "pdf", "locator": {"type": "page", "value": 3}, "label": "The lama"}
    assert page.request.post(f"{base_url}/api/books/{kim['book_id']}/bookmarks", data=body).ok
    page.goto(base_url)
    open_book(page, "Kim")
    open_bookmarks_panel(page)

    expect(bookmark_rows(page)).to_have_count(1)
    row = bookmark_rows(page).first
    assert_tappable(row.get_by_role("button", name="Edit The lama"))
    assert_tappable(row.get_by_role("button", name="Delete The lama"))
    assert_tappable(row.get_by_role("button", name="The lama, page 3"))  # the jump itself
    jump, edit = row.get_by_role("button", name="The lama, page 3"), row.get_by_role("button", name="Edit The lama")
    assert jump.bounding_box()["x"] + jump.bounding_box()["width"] <= edit.bounding_box()["x"]  # side by side

    row.get_by_role("button", name="Edit The lama").tap()
    expect(bookmarks_panel(page).get_by_role("textbox", name="Label")).to_have_value("The lama")


@pytest.mark.parametrize("viewport", [PORTRAIT, LANDSCAPE], ids=["portrait", "landscape"])
def test_the_shelf_fits_without_scrolling_sideways(ipad, library, serve, viewport):
    for path in LONG_TITLES:
        library.pdf(path, pages=12)
    base_url = serve()
    page = ipad(viewport)
    start(page, base_url, "Collected Poems")  # not in a Read folder, so not Finished
    page.goto(base_url)
    expect(page.locator(".shelf-book")).to_have_count(len(LONG_TITLES))
    expect(page.get_by_role("region", name="Continue Reading")).to_be_visible()

    no_sideways_scroll(page)
    for button in page.locator(".shelf-bar button, .shelf-bar select, .shelf-bar input").all():
        assert button.bounding_box()["height"] >= TOUCH_TARGET, button.evaluate("e => e.outerHTML")

    page.get_by_role("button", name="List", exact=True).tap()
    expect(page.get_by_role("table", name="Shelf")).to_be_visible()
    no_sideways_scroll(page)


def test_more_reader_tabs_than_fit_scroll_sideways_and_close_by_tap(ipad, library, serve):
    for path in LONG_TITLES:
        library.pdf(path)
    page = ipad()
    page.goto(serve())
    for opened in range(1, len(LONG_TITLES) + 1):
        show_shelf(page)
        page.locator("#books .book").nth(opened - 1).tap()
        expect(page.locator(".reader-tab")).to_have_count(opened)

    strip = page.get_by_role("tablist", name="Reader Tabs")
    expect(page.locator(".reader-tab")).to_have_count(len(LONG_TITLES))
    assert strip.evaluate("strip => strip.scrollWidth > strip.clientWidth"), "the tabs all fit: nothing to scroll"
    no_sideways_scroll(page)

    last = page.locator(".reader-tab").last
    close = last.locator(".close-tab")
    close.scroll_into_view_if_needed()
    assert_tappable(close)
    assert strip.evaluate("strip => strip.scrollLeft") > 0  # scrolled to reach it
    close.tap()
    expect(page.locator(".reader-tab")).to_have_count(len(LONG_TITLES) - 1)


def test_in_portrait_the_bookmarks_panel_slides_over_the_viewer(ipad, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page = ipad(PORTRAIT)
    page.goto(serve())
    open_book(page, "Kim")
    viewers = page.locator("#viewers")
    width = viewers.bounding_box()["width"]

    open_bookmarks_panel(page)

    assert viewers.bounding_box()["width"] == width
    panel = bookmarks_panel(page).bounding_box()
    assert panel["x"] + panel["width"] <= PORTRAIT["width"]
    assert_tappable(bookmarks_panel(page).get_by_role("button", name="Bookmark this page"))


def test_in_landscape_the_bookmarks_panel_still_sits_beside_the_viewer(ipad, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page = ipad(LANDSCAPE)
    page.goto(serve())
    open_book(page, "Kim")
    viewers = page.locator("#viewers")
    width = viewers.bounding_box()["width"]

    open_bookmarks_panel(page)

    assert viewers.bounding_box()["width"] == width - bookmarks_panel(page).bounding_box()["width"]


def test_on_the_pc_quiet_actions_still_wait_for_hover_and_keep_their_size(page: Page, library, serve):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    page.set_viewport_size(LANDSCAPE)
    page.goto(serve())
    card = shelf_item(page, "Kim")
    finish = card.get_by_role("button", name="Mark as Finished: Kim")

    assert opacity(finish) == 0
    assert finish.bounding_box()["height"] < TOUCH_TARGET
    shelf_card(page, "Kim").hover()
    assert opacity(finish) == 1
