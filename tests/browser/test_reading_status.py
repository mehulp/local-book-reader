"""Marking a Book Finished, from its Reader Tab, its card, its list row or its Continue
Reading card: a "Read" badge, and out of Continue Reading (#35)."""

import re

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import continue_card, continue_reading, open_book, reader_tab, save_reading_position, shelf_card, show_shelf


def build(library, page: Page, serve) -> str:
    """Kim, started (on page 2), and Shogun, never opened. Returns the base URL."""
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    library.pdf("Fiction/Shogun - James Clavell.pdf", pages=3)
    base_url = serve()
    books = {book["title"]: book for book in page.request.get(f"{base_url}/api/books").json()["books"]}
    save_reading_position(page, base_url, books["Kim"], 2)
    return base_url


def read_badge(page: Page, title: str):
    return shelf_card(page, title).get_by_text("Read", exact=True)


def list_row(page: Page, title: str):
    return page.get_by_role("table", name="Shelf").get_by_role("row").filter(
        has=page.get_by_role("rowheader", name=re.compile(f"^{re.escape(title)}\\b"))  # then a badge, if any
    )


def test_a_book_marked_finished_in_its_reader_tab_is_badged_and_leaves_continue_reading(page: Page, library, serve):
    page.goto(build(library, page, serve))
    expect(continue_card(page, "Kim")).to_be_visible()

    open_book(page, "Kim")
    page.get_by_role("button", name="Mark as Finished", exact=True).click()
    expect(page.get_by_role("button", name="Mark as not Finished", exact=True)).to_be_visible()
    show_shelf(page)

    expect(continue_card(page, "Kim")).to_have_count(0)
    expect(read_badge(page, "Kim")).to_be_visible()
    expect(read_badge(page, "Shogun")).to_have_count(0)
    page.get_by_role("button", name="List", exact=True).click()
    expect(list_row(page, "Kim").get_by_text("Read", exact=True)).to_be_visible()

    reader_tab(page, "Kim").click()
    page.get_by_role("button", name="Mark as not Finished", exact=True).click()
    expect(page.get_by_role("button", name="Mark as Finished", exact=True)).to_be_visible()
    show_shelf(page)

    expect(continue_card(page, "Kim")).to_be_visible()
    expect(list_row(page, "Kim").get_by_text("Read", exact=True)).to_have_count(0)


def test_books_are_marked_and_unmarked_from_cards_rows_and_continue_reading_without_a_reload(
    page: Page, library, serve
):
    page.goto(build(library, page, serve))

    continue_reading(page).get_by_role("button", name="Mark Kim as Finished", exact=True).click()
    expect(continue_card(page, "Kim")).to_have_count(0)
    expect(read_badge(page, "Kim")).to_be_visible()

    page.locator("#books").get_by_role("button", name="Mark Kim as not Finished", exact=True).click()
    expect(read_badge(page, "Kim")).to_have_count(0)
    expect(continue_card(page, "Kim")).to_be_visible()

    page.get_by_role("button", name="List", exact=True).click()
    list_row(page, "Shogun").get_by_role("button", name="Mark Shogun as Finished", exact=True).click()
    expect(list_row(page, "Shogun").get_by_text("Read", exact=True)).to_be_visible()
    expect(list_row(page, "Shogun").get_by_role("button", name="Mark Shogun as not Finished", exact=True)).to_be_attached()
