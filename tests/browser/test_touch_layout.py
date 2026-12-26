"""The reader by touch on an iPad (#49): no action hidden behind hover, touch targets big
enough to tap, a Shelf that fits portrait and landscape, a Reader Tabs strip that scrolls,
a Bookmarks panel that slides over the viewer in portrait, and in portrait a top bar of two
rows, the Reader Tabs above the Book's buttons (#63). Played by Chromium with an
iPad's screen, touch and no hover; Safari itself is checked by hand (#53). On the PC,
nothing changes, but for the active tab kept in view in a strip too full to fit."""

import pytest
from playwright.sync_api import Locator, Page, expect

from tests.browser.reader_ui import (
    PORTRAIT,
    book_titled,
    bookmark,
    bookmark_rows,
    bookmarks_panel,
    continue_item,
    open_book,
    open_bookmarks_panel,
    save_reading_position,
    shelf_card,
    show_shelf,
)
from tests.browser.test_duplicates import build as build_duplicates
from tests.browser.test_duplicates import open_duplicates

LANDSCAPE = {"width": 1180, "height": 820}
NARROWEST = {"width": 768, "height": 1024}  # an iPad mini in portrait
WIDEST = {"width": 1366, "height": 1024}  # a 12.9" iPad Pro in landscape
IPAD_PRO_PORTRAIT = {"width": 1024, "height": 1366}  # a 12.9" iPad Pro in portrait
TOUCH_TARGET = 44  # CSS pixels, Apple's minimum
BOOK_FILES_WITH_LONG_TITLES = [
    "Fiction/The Remarkable and Exceedingly Long Adventures of Huckleberry Finn - Mark Twain.pdf",
    "Fiction/Read/Kim - Rudyard Kipling.pdf",
    "Non-fiction/Shivaji and His Times, with a Very Long Subtitle Indeed - Jadunath Sarkar.pdf",
    "Non-fiction/A History of the Peloponnesian War in Eight Books - Thucydides and Richard Crawley.pdf",
    "Poetry/Collected Poems.pdf",
    "Uncategorised Book With A Name That Goes On And On Without Any Author At All.pdf",
]


def shelf_item(page: Page, title: str) -> Locator:
    """A Book's card with its actions beside it."""
    return page.locator("#books .shelf-book").filter(has=page.get_by_role("button", name=title, exact=False))


def opacity(element: Locator) -> float:
    """How opaque the element looks: its own opacity times its ancestors', as opacity isn't
    inherited (a Bookmark row hides its actions' wrapper, not each button)."""
    return element.evaluate(
        """element => {
            let seen = 1;
            for (let node = element; node; node = node.parentElement) seen *= Number(getComputedStyle(node).opacity);
            return seen;
        }"""
    )


def assert_tappable(element: Locator) -> None:
    """Shown without hover, and at least a fingertip in each direction."""
    expect(element).to_be_visible()
    assert opacity(element) == 1, "hidden until hovered"
    box = element.bounding_box()
    assert box["width"] >= TOUCH_TARGET and box["height"] >= TOUCH_TARGET, box


def assert_no_sideways_scroll(page: Page) -> None:
    widths = page.evaluate(
        """() => ({
            page: [document.documentElement.scrollWidth, document.documentElement.clientWidth],
            shelf: [document.getElementById("shelf").scrollWidth, document.getElementById("shelf").clientWidth],
        })"""
    )
    for name, (scroll_width, client_width) in widths.items():
        assert scroll_width <= client_width, f"the {name} scrolls sideways: {scroll_width} > {client_width}"


def start_reading(page: Page, base_url: str, title: str) -> None:
    """Put the Book in Continue Reading."""
    save_reading_position(page, base_url, book_titled(page, base_url, title), 2)


def covers(element: Locator, other: Locator) -> bool:
    """Whether the element is on top at its own centre, and that point lies over the other."""
    box = element.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    under = other.bounding_box()
    on_top = element.evaluate(f"element => element.contains(document.elementFromPoint({x}, {y}))")
    return on_top and under["x"] <= x <= under["x"] + under["width"] and under["y"] <= y <= under["y"] + under["height"]


def shelve_long_titles(library) -> None:
    for book_file in BOOK_FILES_WITH_LONG_TITLES:
        library.pdf(book_file)


def open_in_tabs(page: Page, count: int) -> None:
    """Open the Shelf's first `count` Books by tap, each in its own Reader Tab."""
    for opened in range(1, count + 1):
        show_shelf(page)
        page.locator("#books .book").nth(opened - 1).tap()
        expect(page.locator(".reader-tab")).to_have_count(opened)


def in_view_in_the_strip(page: Page, element: Locator) -> bool:
    """Whether the element lies wholly within the visible part of the Reader Tabs strip."""
    strip = page.get_by_role("tablist", name="Reader Tabs").bounding_box()
    box = element.bounding_box()
    return box["x"] >= strip["x"] - 1 and box["x"] + box["width"] <= strip["x"] + strip["width"] + 1


def same_row(element: Locator, other: Locator) -> bool:
    """Whether the two overlap from top to bottom: side by side, not one above the other."""
    box, other_box = element.bounding_box(), other.bounding_box()
    return box["y"] < other_box["y"] + other_box["height"] and other_box["y"] < box["y"] + box["height"]


def test_mark_as_finished_and_delete_need_no_hover_and_are_big_enough_to_tap(ipad, library, serve):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    base_url = serve()
    page = ipad()
    start_reading(page, base_url, "Kim")
    page.goto(base_url)

    card = shelf_item(page, "Kim")
    assert_tappable(card.get_by_role("button", name="Mark as Finished: Kim"))
    assert_tappable(card.get_by_role("button", name="Delete Kim"))
    cover = shelf_card(page, "Kim").bounding_box()
    actions = card.locator(".card-actions").bounding_box()
    assert actions["y"] >= cover["y"] + cover["height"], "the actions sit over the card"
    # A Continue Reading card has no Delete, by touch or with a mouse: only Mark as Finished.
    assert_tappable(continue_item(page, "Kim").get_by_role("button", name="Mark as Finished: Kim"))
    expect(continue_item(page, "Kim").get_by_role("button", name="Delete Kim")).to_have_count(0)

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
    bookmark(page, base_url, "Kim", 3, "The lama")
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
    label = bookmarks_panel(page).get_by_role("textbox", name="Label")
    expect(label).to_have_value("The lama")
    assert label.bounding_box()["height"] >= TOUCH_TARGET


def test_the_settings_path_and_the_carry_over_box_are_big_enough_to_tap(ipad, library, serve):
    build_duplicates(library)
    base_url = serve()
    page = ipad()
    page.goto(base_url)
    page.get_by_role("button", name="Settings", exact=True).tap()
    path = page.get_by_role("dialog", name="Settings").get_by_role("textbox")
    assert path.bounding_box()["height"] >= TOUCH_TARGET
    page.keyboard.press("Escape")

    books = page.request.get(f"{base_url}/api/duplicates").json()["sets"][0]["books"]
    save_reading_position(page, base_url, books[0], 3)
    page.reload()
    view = open_duplicates(page)
    view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies").tap()
    view.get_by_role("button", name="Move Fiction/Scans/The Stranger - Albert Camus (2).pdf to Duplicates").tap()
    confirmation = page.get_by_role("dialog", name="Move The Stranger to Duplicates?")
    carry_over = confirmation.locator("label").filter(has=page.get_by_role("checkbox"))
    assert carry_over.bounding_box()["height"] >= TOUCH_TARGET
    carry_over.get_by_text("Carry my place").tap()  # the label's text, not the small box itself
    expect(confirmation.get_by_role("checkbox")).to_be_checked()


@pytest.mark.parametrize(
    "viewport", [NARROWEST, PORTRAIT, LANDSCAPE, WIDEST], ids=["narrowest", "portrait", "landscape", "widest"]
)
def test_the_shelf_and_the_top_bars_fit_without_scrolling_sideways(ipad, library, serve, viewport):
    for book_file in BOOK_FILES_WITH_LONG_TITLES:
        library.pdf(book_file, pages=12)
    base_url = serve()
    page = ipad(viewport)
    start_reading(page, base_url, "Collected Poems")  # not in a Read folder, so not Finished
    page.goto(base_url)
    expect(page.locator(".shelf-book")).to_have_count(len(BOOK_FILES_WITH_LONG_TITLES))
    expect(page.get_by_role("region", name="Continue Reading")).to_be_visible()

    assert_no_sideways_scroll(page)
    for control in page.locator(".shelf-bar button, .shelf-bar select, .shelf-bar input").all():
        assert control.bounding_box()["height"] >= TOUCH_TARGET, control.evaluate("e => e.outerHTML")

    page.get_by_role("button", name="List", exact=True).tap()
    expect(page.get_by_role("table", name="Shelf")).to_be_visible()
    assert_no_sideways_scroll(page)

    page.get_by_role("button", name="Collected Poems", exact=True).tap()  # the list's Title
    expect(page.get_by_role("button", name="Bookmarks", exact=True)).to_be_visible()
    assert_no_sideways_scroll(page)
    for control in page.locator(".bar-button:visible").all():  # the Reader's top bar
        box = control.bounding_box()
        assert box["x"] + box["width"] <= viewport["width"], control.evaluate("e => e.outerHTML")
        assert_tappable(control)


def test_more_reader_tabs_than_fit_scroll_sideways_and_close_by_tap(ipad, library, serve):
    shelve_long_titles(library)
    page = ipad()
    page.goto(serve())
    open_in_tabs(page, len(BOOK_FILES_WITH_LONG_TITLES))

    strip = page.get_by_role("tablist", name="Reader Tabs")
    expect(page.locator(".reader-tab")).to_have_count(len(BOOK_FILES_WITH_LONG_TITLES))
    assert strip.evaluate("strip => strip.scrollWidth > strip.clientWidth"), "the tabs all fit: nothing to scroll"
    assert_no_sideways_scroll(page)

    close = page.locator(".reader-tab").last.locator(".close-tab")
    strip.evaluate("strip => { strip.scrollLeft = 0; }")
    assert close.bounding_box()["x"] >= strip.bounding_box()["x"] + strip.bounding_box()["width"], "already in view"
    close.scroll_into_view_if_needed()
    assert strip.evaluate("strip => strip.scrollLeft") > 0  # the strip scrolled to bring it in
    assert_tappable(close)
    close.tap()
    expect(page.locator(".reader-tab")).to_have_count(len(BOOK_FILES_WITH_LONG_TITLES) - 1)


def test_in_portrait_the_bookmarks_panel_slides_over_the_viewer(ipad, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page = ipad(PORTRAIT)
    page.goto(serve())
    open_book(page, "Kim")
    viewers = page.locator("#viewers")
    width = viewers.bounding_box()["width"]

    open_bookmarks_panel(page)

    assert viewers.bounding_box()["width"] == width
    assert covers(bookmarks_panel(page), page.locator("iframe.viewer:not([hidden])"))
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


def test_on_the_pc_quiet_actions_still_wait_for_hover_or_focus_and_keep_their_size(page: Page, library, serve):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    library.pdf("Fiction/Amy.pdf", pages=3)
    page.set_viewport_size(LANDSCAPE)
    page.goto(serve())
    finish = shelf_item(page, "Kim").get_by_role("button", name="Mark as Finished: Kim")
    delete = shelf_item(page, "Amy").get_by_role("button", name="Delete Amy")

    assert opacity(finish) == 0 and opacity(delete) == 0
    assert finish.bounding_box()["height"] < TOUCH_TARGET
    shelf_card(page, "Kim").hover()
    assert opacity(finish) == 1
    shelf_card(page, "Amy").focus()
    page.keyboard.press("Tab")  # to Amy's Mark as Finished
    page.keyboard.press("Tab")  # to Amy's Delete
    expect(delete).to_be_focused()
    assert opacity(delete) == 1


def test_on_the_pc_a_bookmarks_actions_still_wait_for_hover(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=5)
    base_url = serve()
    bookmark(page, base_url, "Kim", 3, "The lama")
    page.set_viewport_size(LANDSCAPE)
    page.goto(base_url)
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    expect(bookmark_rows(page)).to_have_count(1)
    edit = bookmark_rows(page).first.get_by_role("button", name="Edit The lama")

    page.evaluate("document.activeElement.blur()")  # shown on focus too, so take focus away
    page.mouse.move(0, 0)
    assert opacity(edit) == 0
    bookmark_rows(page).first.hover()
    assert opacity(edit) == 1


def test_a_narrow_pc_window_still_gives_the_bookmarks_panel_its_width(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.set_viewport_size(PORTRAIT)  # as narrow as an iPad in portrait, but with a mouse
    page.goto(serve())
    open_book(page, "Kim")
    viewers = page.locator("#viewers")
    width = viewers.bounding_box()["width"]

    open_bookmarks_panel(page)

    assert viewers.bounding_box()["width"] == width - bookmarks_panel(page).bounding_box()["width"]


@pytest.mark.parametrize("viewport", [PORTRAIT, IPAD_PRO_PORTRAIT], ids=["portrait", "ipad-pro-portrait"])
def test_in_portrait_the_tab_strip_is_as_wide_as_the_screen_above_the_books_buttons(ipad, library, serve, viewport):
    shelve_long_titles(library)
    page = ipad(viewport)
    page.goto(serve())
    open_in_tabs(page, 4)

    bar_width = page.locator(".topbar").evaluate(
        "bar => bar.clientWidth - parseFloat(getComputedStyle(bar).paddingLeft) - parseFloat(getComputedStyle(bar).paddingRight)"
    )
    strip_box = page.get_by_role("tablist", name="Reader Tabs").bounding_box()
    assert strip_box["width"] == bar_width
    buttons = page.locator(".bar-button:visible").all()
    assert len(buttons) == 5  # Book Mode, Bookmarks, Dictionary, Finished and Delete
    for button in buttons:
        assert button.bounding_box()["y"] >= strip_box["y"] + strip_box["height"], button.evaluate("e => e.outerHTML")
        assert_tappable(button)


def test_in_portrait_the_tabs_stay_put_between_the_shelf_and_a_book(ipad, library, serve):
    shelve_long_titles(library)
    page = ipad()
    page.goto(serve())
    open_in_tabs(page, 1)
    tab = page.locator(".reader-tab").first
    on_a_book = tab.bounding_box()["y"]

    show_shelf(page)

    assert abs(tab.bounding_box()["y"] - on_a_book) <= 1  # a border's width, not a row's


@pytest.mark.parametrize("viewport", [PORTRAIT, LANDSCAPE], ids=["portrait", "landscape"])
def test_the_shelf_tab_is_never_squashed(ipad, library, serve, viewport):
    shelve_long_titles(library)
    page = ipad(viewport)
    page.goto(serve())
    open_in_tabs(page, len(BOOK_FILES_WITH_LONG_TITLES))

    page.get_by_role("tablist", name="Reader Tabs").evaluate("strip => { strip.scrollLeft = 0; }")
    shelf_tab = page.get_by_role("tab", name="Shelf", exact=True)
    assert shelf_tab.evaluate("tab => tab.scrollWidth <= tab.clientWidth"), "the Shelf tab is squashed"
    assert shelf_tab.bounding_box()["width"] >= TOUCH_TARGET


@pytest.mark.parametrize("viewport", [PORTRAIT, LANDSCAPE], ids=["portrait", "landscape"])
def test_the_active_books_tab_is_scrolled_into_view(ipad, library, serve, viewport):
    shelve_long_titles(library)
    page = ipad(viewport)
    page.goto(serve())
    open_in_tabs(page, len(BOOK_FILES_WITH_LONG_TITLES))
    tabs = page.locator(".reader-tab")
    assert in_view_in_the_strip(page, tabs.last), "the Book just opened is off the strip"

    show_shelf(page)  # the strip scrolls back to the Shelf tab, at its start
    assert not in_view_in_the_strip(page, tabs.last)
    page.locator("#books .book").nth(len(BOOK_FILES_WITH_LONG_TITLES) - 1).tap()  # open already

    expect(tabs.last.locator('[aria-selected="true"]')).to_have_count(1)
    assert in_view_in_the_strip(page, tabs.last), "the Book switched to is off the strip"


def test_turning_the_ipad_keeps_the_active_tab_in_view(ipad, library, serve):
    shelve_long_titles(library)
    page = ipad(PORTRAIT)
    page.goto(serve())
    open_in_tabs(page, 4)  # they fit in portrait's full-width strip, but not beside the buttons
    last = page.locator(".reader-tab").last

    page.set_viewport_size(LANDSCAPE)

    page.wait_for_function("() => innerWidth === %d" % LANDSCAPE["width"])
    expect(last).to_be_visible()
    page.wait_for_timeout(200)  # the resize is handled a frame later
    assert in_view_in_the_strip(page, last), "turned, the active tab is off the strip"


@pytest.mark.parametrize("viewport", [LANDSCAPE, WIDEST], ids=["landscape", "widest"])
def test_in_landscape_the_top_bar_stays_one_row(ipad, library, serve, viewport):
    shelve_long_titles(library)
    page = ipad(viewport)
    page.goto(serve())
    open_in_tabs(page, 2)

    strip = page.get_by_role("tablist", name="Reader Tabs")
    for button in page.locator(".bar-button:visible").all():
        assert same_row(button, strip), button.evaluate("e => e.outerHTML")


def test_a_narrow_pc_window_keeps_one_row(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.set_viewport_size(PORTRAIT)  # as narrow as an iPad in portrait, but with a mouse
    page.goto(serve())
    open_book(page, "Kim")

    strip = page.get_by_role("tablist", name="Reader Tabs")
    for button in page.locator(".bar-button:visible").all():
        assert same_row(button, strip), button.evaluate("e => e.outerHTML")


def test_in_portrait_the_dictionary_opens_clear_of_the_tabs(ipad, library, serve):
    shelve_long_titles(library)
    page = ipad()
    page.goto(serve())
    open_in_tabs(page, 2)

    page.get_by_role("button", name="Dictionary", exact=True).tap()

    popover = page.get_by_role("dialog", name="Dictionary")
    expect(popover).to_be_visible()
    strip = page.get_by_role("tablist", name="Reader Tabs").bounding_box()
    assert popover.bounding_box()["y"] >= strip["y"] + strip["height"]
