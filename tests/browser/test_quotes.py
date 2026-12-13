"""A passage selected in the viewer is quoted into a new Bookmark's Note (#52): "Bookmark
this page" bookmarks the page the passage starts on, and the Note opens with it in
quotes, ready for a thought. With nothing selected, or a form already open, nothing
changes."""

import re

import pytest
from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    PORTRAIT,
    active_viewer,
    bookmark,
    bookmark_rows,
    bookmarks_panel,
    book_titled,
    open_book,
    open_bookmarks_panel,
    reader_tab,
    select_in_viewer,
    viewer_eval,
    words_at,
)

LINES = "Call me Ishmael. Some years ago, never mind how long\nprecisely, I thought I would sail about a little."
QUOTE = "“Some years ago, never mind how long precisely, I thought I would sail about a little.”\n\n"
SHORT_PAGE = (595, 200)  # points: short enough that the next page shows below the current one
NOTE_LIMIT = 20000


@pytest.fixture
def moby(library):
    library.pdf("Fiction/Moby Dick.pdf", pages=4, text=LINES, page_size=SHORT_PAGE)


def note(page: Page):
    return bookmarks_panel(page).get_by_role("textbox", name="Note")


def label(page: Page):
    return bookmarks_panel(page).get_by_role("textbox", name="Label")


def bookmark_this_page(page: Page):
    return bookmarks_panel(page).get_by_role("button", name="Bookmark this page")


def drag_across(page: Page, first: str, last: str, number: int) -> None:
    """Select from the start of `first` to the end of `last` on page `number`, by mouse."""
    start, end = words_at(page, first, number), words_at(page, last, number)
    page.mouse.move(start["x"] + 1, start["y"] + start["height"] / 2)
    page.mouse.down()
    page.mouse.move(end["x"] + end["width"] - 1, end["y"] + end["height"] / 2, steps=10)
    page.mouse.up()


def pan(page: Page, x: float, y: float, up: float) -> None:
    """Drag a finger up the window from (x, y), as to scroll on."""
    cdp = page.context.new_cdp_session(page)
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for step in range(1, 11):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y - up * step / 10}]})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.detach()


def notes_saved(page: Page, base_url: str, title: str) -> list[tuple[int, str]]:
    book = book_titled(page, base_url, title)
    bookmarks = page.request.get(f"{base_url}/api/books/{book['book_id']}/bookmarks").json()["bookmarks"]
    return [(found["locator"]["value"], found["note"]) for found in bookmarks]


def test_a_passage_selected_on_another_page_is_quoted_into_a_bookmark_on_its_page(page: Page, moby, serve):
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    viewer_eval(page, "() => { PDFViewerApplication.page = 2; }")
    drag_across(page, "Some", "little.", 3)  # wrapping onto a second line, on page 3, below
    assert viewer_eval(page, "() => PDFViewerApplication.page") == 2

    bookmark_this_page(page).click()

    expect(label(page)).to_have_value("Page 3")
    expect(note(page)).to_have_value(QUOTE)
    expect(note(page)).to_be_focused()
    assert note(page).evaluate("note => [note.selectionStart, note.selectionEnd]") == [len(QUOTE)] * 2

    page.keyboard.type("Restless.")
    bookmarks_panel(page).get_by_role("button", name="Save").click()

    expect(bookmark_rows(page)).to_have_count(1)
    expect(bookmark_rows(page).first).to_contain_text("p. 3")
    assert notes_saved(page, base_url, "Moby Dick") == [(3, QUOTE + "Restless.")]


def test_with_nothing_selected_the_note_is_empty(page: Page, moby, serve):
    page.goto(serve())
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    viewer_eval(page, "() => { PDFViewerApplication.page = 2; }")

    bookmark_this_page(page).click()

    expect(label(page)).to_have_value("Page 2")
    expect(label(page)).to_be_focused()
    expect(note(page)).to_have_value("")


def test_a_click_on_the_pages_forgets_the_passage(page: Page, moby, serve):
    page.goto(serve())
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    drag_across(page, "Some", "long", 1)
    lines = words_at(page, "Call", 1)

    page.mouse.click(lines["x"] + lines["width"] / 2, lines["y"] + 60)  # on page 1, under its text
    bookmark_this_page(page).click()

    expect(label(page)).to_have_value("Page 1")
    expect(note(page)).to_have_value("")


def test_a_tab_switch_forgets_the_passage(page: Page, moby, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())
    open_book(page, "Moby Dick")
    drag_across(page, "Some", "long", 1)
    open_book(page, "Kim")

    reader_tab(page, "Moby Dick").click()
    assert viewer_eval(page, "() => getSelection().toString()") == "Some years ago, never mind how long"  # still shown
    open_bookmarks_panel(page)
    bookmark_this_page(page).click()

    expect(note(page)).to_have_value("")


def test_a_form_already_open_keeps_what_was_typed(page: Page, moby, serve):
    base_url = serve()
    bookmark(page, base_url, "Moby Dick", 1, "Opening", note="Call me.")
    page.goto(base_url)
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    bookmark_this_page(page).click()
    note(page).fill("My own thought")

    drag_across(page, "Some", "long", 1)

    expect(bookmark_this_page(page)).to_be_hidden()  # no second form to quote into
    expect(note(page)).to_have_value("My own thought")
    bookmarks_panel(page).get_by_role("button", name="Cancel").click()

    bookmarks_panel(page).get_by_role("button", name="Edit Opening").click()  # an edit isn't new

    expect(note(page)).to_have_value("Call me.")


def test_a_passage_too_long_for_a_note_is_cut_at_a_word(page: Page, library, serve):
    words = [f"w{number:05}" for number in range(1, 3601)]  # 25,199 characters, in lines of 8
    lines = "\n".join(" ".join(words[at : at + 8]) for at in range(0, len(words), 8))
    library.pdf("Fiction/Long.pdf", text=lines, page_size=(595, 8000))  # one tall page holds them
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Long")
    open_bookmarks_panel(page)
    expect(active_viewer(page).locator(".textLayer span").first).to_be_attached()
    viewer_eval(
        page,
        """() => {
            const range = document.createRange();
            range.selectNodeContents(document.querySelector('.page[data-page-number="1"] .textLayer'));
            getSelection().removeAllRanges();
            getSelection().addRange(range);
        }""",
    )

    bookmark_this_page(page).click()

    quote = note(page).input_value()
    assert len(quote) <= NOTE_LIMIT, len(quote)
    assert len(quote) > NOTE_LIMIT - 10, len(quote)  # as much as fits
    assert re.fullmatch(r"“w00001 (w\d{5} )+w\d{5}…”\n\n", quote), quote[-40:]
    bookmarks_panel(page).get_by_role("button", name="Save").click()
    expect(bookmark_rows(page)).to_have_count(1)
    assert notes_saved(page, base_url, "Long") == [(1, quote)]


def test_by_touch_a_passage_is_quoted_after_a_pan_and_though_the_tap_on_the_button_ends_it(ipad, moby, serve):
    page = ipad(PORTRAIT)
    page.goto(serve())
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    active_viewer(page).locator("#viewerContainer").focus()  # as the long press leaves it
    select_in_viewer(page, "Some years ago", 2)
    words = words_at(page, "Call", 2)
    pan(page, words["x"] + 100, words["y"] + 80, up=60)  # reading on a little

    viewer_eval(page, "() => getSelection().removeAllRanges()")  # as Safari may as the button is tapped
    bookmark_this_page(page).tap()

    expect(label(page)).to_have_value("Page 2")
    expect(note(page)).to_have_value("“Some years ago”\n\n")


def test_by_touch_a_tap_on_the_page_forgets_the_passage(ipad, moby, serve):
    page = ipad(PORTRAIT)
    page.goto(serve())
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    select_in_viewer(page, "Some years ago", 2)
    words = words_at(page, "Call", 2)

    page.touchscreen.tap(words["x"] + 100, words["y"] + 80)  # on page 2, under its text
    bookmark_this_page(page).tap()

    expect(note(page)).to_have_value("")


def test_a_right_click_on_the_passage_keeps_it_though_it_goes_once_focus_has_left(page: Page, moby, serve):
    page.goto(serve())
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    drag_across(page, "Some", "long", 1)
    words = words_at(page, "Some", 1)

    page.mouse.click(words["x"] + 5, words["y"] + words["height"] / 2, button="right")  # to copy it
    bookmarks_panel(page).get_by_role("heading", name="Bookmarks").click()  # focus leaves the viewer
    viewer_eval(page, "() => getSelection().removeAllRanges()")  # and its selection goes, as on an iPad
    bookmark_this_page(page).click()

    expect(note(page)).to_have_value("“Some years ago, never mind how long”\n\n")


def test_anything_else_in_the_viewer_that_ends_the_selection_forgets_the_passage(page: Page, moby, serve):
    page.goto(serve())
    open_book(page, "Moby Dick")
    open_bookmarks_panel(page)
    drag_across(page, "Some", "long", 1)

    active_viewer(page).locator("#next").click()  # its toolbar: the selection goes
    expect(active_viewer(page).locator("#pageNumber")).to_have_value("2")
    assert viewer_eval(page, "() => getSelection().toString()") == ""
    bookmark_this_page(page).click()

    expect(label(page)).to_have_value("Page 2")
    expect(note(page)).to_have_value("")
