"""Bookmarks in the Reader Tab: save the page you're on, and jump back to it (#38)."""

import re

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    bookmark_rows,
    bookmarks_panel,
    open_book,
    open_bookmarks_panel,
    reader_tab,
    save_reading_position,
    shelf_card,
    show_shelf,
)
from tests.browser.test_reading_position import (
    record_saves,
    scroll_to,
    viewer_eval,
    wait_for_save,
    wait_until_page_top_is,
)


def bookmark(page: Page, base_url: str, title: str, number: int, label: str) -> None:
    """Bookmark a page of the Book through the API, before the test opens the reader."""
    book = next(book for book in page.request.get(f"{base_url}/api/books").json()["books"] if book["title"] == title)
    body = {"format": "pdf", "locator": {"type": "page", "value": number}, "label": label}
    assert page.request.post(f"{base_url}/api/books/{book['book_id']}/bookmarks", data=body).ok


def viewer_page_number(page: Page) -> int:
    return viewer_eval(page, "() => PDFViewerApplication.pdfViewer.currentPageNumber")


def wait_until_shown_from_the_top(page: Page, number: int) -> None:
    """The page's content starts at the viewer's top edge: its border is just above."""
    border = viewer_eval(page, "([n]) => PDFViewerApplication.pdfViewer.getPageView(n - 1).div.clientTop", number)
    wait_until_page_top_is(page, number, -border)


def test_bookmark_the_page_you_are_on_and_jump_back_to_it(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10, text="Kim")
    saves = record_saves(page)
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    expect(bookmarks_panel(page)).to_contain_text("No Bookmarks yet.")

    scroll_to(page, 7, 0.3)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 7)
    bookmarks_panel(page).get_by_role("button", name="Bookmark this page").click()
    label = bookmarks_panel(page).get_by_role("textbox", name="Label")
    expect(label).to_have_value("Page 7")
    label.fill("The lama")
    bookmarks_panel(page).get_by_role("button", name="Save").click()
    expect(bookmark_rows(page)).to_have_text([re.compile(r"p\. 7\s*The lama")])

    scroll_to(page, 2, 0)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 2)
    bookmarks_panel(page).get_by_role("button", name="The lama, page 7").click()

    wait_until_shown_from_the_top(page, 7)
    saved = wait_for_save(page, saves, lambda save: save["locator"]["value"] == 7 and save["scroll_ratio"] == 0)
    assert saved["locator"] == {"type": "page", "value": 7}

    page.reload()
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    expect(bookmark_rows(page)).to_have_text([re.compile(r"p\. 7\s*The lama")])


def test_a_bookmark_clicked_while_the_book_restores_waits_for_the_restore(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=12, text="Kim")
    base_url = serve()
    kim = page.request.get(f"{base_url}/api/books").json()["books"][0]
    save_reading_position(page, base_url, kim, 5, 0.5)
    body = {"format": "pdf", "locator": {"type": "page", "value": 9}, "label": "The Great Game"}
    assert page.request.post(f"{base_url}/api/books/{kim['book_id']}/bookmarks", data=body).ok
    saves = record_saves(page)
    held = []
    page.route(
        "**/position", lambda route: held.append(route) if route.request.method == "GET" else route.fallback()
    )
    page.goto(base_url)
    with page.expect_request(lambda request: request.url.endswith("/position") and request.method == "GET"):
        shelf_card(page, "Kim").click()  # its saved place, held back
    open_bookmarks_panel(page)

    bookmarks_panel(page).get_by_role("button", name="The Great Game, page 9").click()
    held[0].continue_()

    wait_until_shown_from_the_top(page, 9)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 9)
    assert all(save["locator"]["value"] != 1 for save in saves), saves


def test_an_unreadable_book_has_no_bookmarks(page: Page, library, serve):
    library.pdf("Fiction/Locked.pdf", password="secret")
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve())

    page.locator("#books").get_by_role("button", name=re.compile("^Locked")).click()
    expect(page.get_by_role("button", name="Bookmarks", exact=True)).to_be_hidden()
    open_book(page, "Kim")
    expect(page.get_by_role("button", name="Bookmarks", exact=True)).to_be_visible()
    show_shelf(page)
    expect(page.get_by_role("button", name="Bookmarks", exact=True)).to_be_hidden()


def test_switching_tabs_never_shows_the_other_books_bookmarks(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Amy.pdf", pages=10)
    base_url = serve()
    bookmark(page, base_url, "Kim", 7, "The lama")
    bookmark(page, base_url, "Amy", 2, "Bath")
    page.goto(base_url)
    open_book(page, "Amy")
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    expect(bookmark_rows(page)).to_have_text([re.compile("The lama")])

    held = []
    page.route("**/bookmarks", lambda route: held.append(route))
    reader_tab(page, "Amy").click()
    expect(bookmark_rows(page)).to_have_count(0)  # not Kim's, while Amy's are on their way
    held[0].abort()
    expect(bookmarks_panel(page)).to_contain_text("Couldn't load the Bookmarks.")
    expect(bookmark_rows(page)).to_have_count(0)


def test_a_bookmark_jumps_to_its_page_when_pages_scroll_one_at_a_time(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=12, text="Kim")
    base_url = serve()
    bookmark(page, base_url, "Kim", 9, "The Great Game")
    saves = record_saves(page)
    page.goto(base_url)
    viewer = open_book(page, "Kim")
    viewer.locator("#secondaryToolbarToggleButton").click()
    viewer.locator("#scrollPage").click()
    open_bookmarks_panel(page)

    bookmarks_panel(page).get_by_role("button", name="The Great Game, page 9").click()

    expect(viewer.locator("#pageNumber")).to_have_value("9")
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 9)


def test_a_bookmark_past_the_last_page_jumps_to_the_last_page(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10, text="Kim")
    base_url = serve()
    bookmark(page, base_url, "Kim", 50, "From the longer edition")
    page.goto(base_url)
    viewer = open_book(page, "Kim")
    open_bookmarks_panel(page)

    bookmarks_panel(page).get_by_role("button", name="From the longer edition, page 50").click()

    expect(viewer.locator("#pageNumber")).to_have_value("10")


def test_the_bookmark_form_keeps_its_label_and_hands_focus_back(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10)
    page.goto(serve())
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    add = bookmarks_panel(page).get_by_role("button", name="Bookmark this page")
    label = bookmarks_panel(page).get_by_role("textbox", name="Label")

    add.click()
    label.fill("Half typ")
    reader_tab(page, "Kim").click()  # the tab already showing
    expect(label).to_have_value("Half typ")

    bookmarks_panel(page).get_by_role("button", name="Cancel").click()
    expect(add).to_be_focused()
    add.click()
    label.fill("The lama")
    label.press("Enter")
    expect(bookmark_rows(page)).to_have_text([re.compile("The lama")])
    expect(add).to_be_focused()


def test_a_bookmark_keeps_a_multi_line_note_to_edit_later(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10, text="Kim")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    scroll_to(page, 4, 0)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 4)

    bookmarks_panel(page).get_by_role("button", name="Bookmark this page").click()
    bookmarks_panel(page).get_by_role("textbox", name="Label").fill("The lama")
    bookmarks_panel(page).get_by_role("textbox", name="Note").fill("He seeks the River of the Arrow.\nKim goes with him.")
    bookmarks_panel(page).get_by_role("button", name="Save").click()
    expect(bookmark_rows(page)).to_have_text([re.compile(r"p\. 4\s*The lama\s*He seeks the River of the Arrow\.")])
    expect(bookmark_rows(page)).not_to_contain_text("Kim goes with him")

    page.reload()
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    bookmarks_panel(page).get_by_role("button", name="Edit The lama").click()
    note = bookmarks_panel(page).get_by_role("textbox", name="Note")
    expect(note).to_have_value("He seeks the River of the Arrow.\nKim goes with him.")
    expect(note).to_be_focused()
    bookmarks_panel(page).get_by_role("textbox", name="Label").fill("The River")
    note.fill("Found at last.")
    bookmarks_panel(page).get_by_role("button", name="Save").click()

    expect(bookmark_rows(page)).to_have_text([re.compile(r"p\. 4\s*The River\s*Found at last\.")])
    expect(bookmarks_panel(page).get_by_role("button", name="Edit The River")).to_be_focused()


def test_a_bare_bookmark_is_deleted_at_once_and_one_with_a_note_asks_first(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10)
    base_url = serve()
    bookmark(page, base_url, "Kim", 2, "Bare")
    kim = page.request.get(f"{base_url}/api/books").json()["books"][0]
    body = {"format": "pdf", "locator": {"type": "page", "value": 7}, "label": "The lama", "note": "Keep this"}
    assert page.request.post(f"{base_url}/api/books/{kim['book_id']}/bookmarks", data=body).ok
    page.goto(base_url)
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    expect(bookmark_rows(page)).to_have_count(2)

    bookmarks_panel(page).get_by_role("button", name="Delete Bare").click()
    expect(bookmark_rows(page)).to_have_text([re.compile("The lama")])

    bookmarks_panel(page).get_by_role("button", name="Delete The lama").click()
    confirm = page.get_by_role("dialog", name="Delete this Bookmark?")
    expect(confirm).to_contain_text("Keep this")
    confirm.get_by_role("button", name="Cancel").click()
    expect(confirm).to_be_hidden()
    page.reload()
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    expect(bookmark_rows(page)).to_have_text([re.compile("The lama")])

    bookmarks_panel(page).get_by_role("button", name="Delete The lama").click()
    confirm.get_by_role("button", name="Delete").click()
    expect(bookmark_rows(page)).to_have_count(0)
    expect(bookmarks_panel(page)).to_contain_text("No Bookmarks yet.")
    expect(bookmarks_panel(page).get_by_role("button", name="Bookmark this page")).to_be_focused()


def bookmark_with_note(page: Page, base_url: str, title: str, number: int, label: str, note: str) -> None:
    book = next(book for book in page.request.get(f"{base_url}/api/books").json()["books"] if book["title"] == title)
    body = {"format": "pdf", "locator": {"type": "page", "value": number}, "label": label, "note": note}
    assert page.request.post(f"{base_url}/api/books/{book['book_id']}/bookmarks", data=body).ok


def test_an_unsaved_edit_outlasts_a_reload_of_the_list_the_panel_closing_and_a_tab_switch(
    page: Page, library, serve
):
    library.pdf("Fiction/Kim.pdf", pages=10)
    library.pdf("Fiction/Amy.pdf", pages=10)
    base_url = serve()
    bookmark(page, base_url, "Kim", 2, "Bare")
    bookmark_with_note(page, base_url, "Kim", 7, "The lama", "A Note")
    page.goto(base_url)
    open_book(page, "Amy")
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    note = bookmarks_panel(page).get_by_role("textbox", name="Note")

    bookmarks_panel(page).get_by_role("button", name="Edit The lama").click()
    note.fill("Changed, not saved yet")
    bookmarks_panel(page).get_by_role("button", name="Delete Bare").click()
    expect(bookmarks_panel(page).get_by_role("button", name="Delete Bare")).to_have_count(0)
    expect(note).to_have_value("Changed, not saved yet")

    page.get_by_role("button", name="Bookmarks", exact=True).click()
    open_bookmarks_panel(page)
    expect(note).to_have_value("Changed, not saved yet")

    reader_tab(page, "Amy").click()
    expect(note).to_be_hidden()
    expect(bookmarks_panel(page)).to_contain_text("No Bookmarks yet.")
    reader_tab(page, "Kim").click()
    expect(note).to_have_value("Changed, not saved yet")
    bookmarks_panel(page).get_by_role("button", name="Save").click()
    expect(bookmark_rows(page)).to_have_text([re.compile(r"The lama\s*Changed, not saved yet")])


def test_editing_another_bookmark_asks_before_discarding_changes(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10)
    base_url = serve()
    bookmark(page, base_url, "Kim", 2, "Bare")
    bookmark_with_note(page, base_url, "Kim", 7, "The lama", "A Note")
    page.goto(base_url)
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    label = bookmarks_panel(page).get_by_role("textbox", name="Label")
    discard = page.get_by_role("dialog", name="Discard your changes?")

    bookmarks_panel(page).get_by_role("button", name="Edit Bare").click()
    bookmarks_panel(page).get_by_role("button", name="Edit The lama").click()  # nothing changed: no question
    expect(label).to_have_value("The lama")

    bookmarks_panel(page).get_by_role("textbox", name="Note").fill("Changed")
    bookmarks_panel(page).get_by_role("button", name="Edit Bare").click()
    discard.get_by_role("button", name="Keep editing").click()
    expect(discard).to_be_hidden()
    expect(bookmarks_panel(page).get_by_role("textbox", name="Note")).to_have_value("Changed")

    bookmarks_panel(page).get_by_role("button", name="Edit Bare").click()
    discard.get_by_role("button", name="Discard").click()
    expect(label).to_have_value("Bare")
    expect(bookmarks_panel(page).get_by_role("textbox", name="Note")).to_have_value("")


def test_a_delete_that_fails_keeps_the_bookmark_and_the_open_edit(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10)
    base_url = serve()
    bookmark(page, base_url, "Kim", 2, "Bare")
    bookmark(page, base_url, "Kim", 7, "The lama")
    page.goto(base_url)
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    page.route("**/bookmarks/*", lambda route: route.abort() if route.request.method == "DELETE" else route.fallback())

    bookmarks_panel(page).get_by_role("button", name="Edit The lama").click()
    bookmarks_panel(page).get_by_role("textbox", name="Note").fill("Half written")
    bookmarks_panel(page).get_by_role("button", name="Delete Bare").click()

    expect(bookmarks_panel(page)).to_contain_text("Couldn't delete the Bookmark")
    expect(bookmarks_panel(page).get_by_role("button", name="Bare, page 2")).to_be_visible()
    expect(bookmarks_panel(page).get_by_role("textbox", name="Note")).to_have_value("Half written")


def test_a_rows_name_carries_the_first_line_of_its_note(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10)
    base_url = serve()
    bookmark_with_note(page, base_url, "Kim", 7, "The lama", "\r\n  He seeks the River.\r\nKim follows.")
    page.goto(base_url)
    open_book(page, "Kim")
    open_bookmarks_panel(page)

    expect(bookmarks_panel(page).get_by_role("button", name="The lama, page 7: He seeks the River.", exact=True)).to_be_visible()
    expect(bookmark_rows(page)).not_to_contain_text("Kim follows")
