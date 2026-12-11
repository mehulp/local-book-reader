"""Bookmarks in the Reader Tab: save the page you're on, and jump back to it (#38)."""

import re

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import open_book, save_reading_position, show_shelf
from tests.browser.test_reading_position import (
    record_saves,
    scroll_to,
    viewer_eval,
    wait_for_save,
    wait_until_page_top_is,
)


def panel(page: Page):
    return page.get_by_role("complementary", name="Bookmarks")


def open_panel(page: Page) -> None:
    page.get_by_role("button", name="Bookmarks", exact=True).click()
    expect(panel(page)).to_be_visible()


def bookmark_rows(page: Page):
    return panel(page).get_by_role("listitem")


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
    open_panel(page)
    expect(panel(page)).to_contain_text("No Bookmarks yet.")

    scroll_to(page, 7, 0.3)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 7)
    panel(page).get_by_role("button", name="Bookmark this page").click()
    label = panel(page).get_by_role("textbox", name="Label")
    expect(label).to_have_value("Page 7")
    label.fill("The lama")
    panel(page).get_by_role("button", name="Save").click()
    expect(bookmark_rows(page)).to_have_text([re.compile(r"p\. 7\s*The lama")])

    scroll_to(page, 2, 0)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 2)
    panel(page).get_by_role("button", name="The lama, page 7").click()

    wait_until_shown_from_the_top(page, 7)
    saved = wait_for_save(page, saves, lambda save: save["locator"]["value"] == 7 and save["scroll_ratio"] == 0)
    assert saved["locator"] == {"type": "page", "value": 7}

    page.reload()
    open_book(page, "Kim")
    open_panel(page)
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
    page.locator("#books").get_by_role("button", name=re.compile("^Kim")).click()  # its saved place, held back
    open_panel(page)

    panel(page).get_by_role("button", name="The Great Game, page 9").click()
    page.wait_for_timeout(300)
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
