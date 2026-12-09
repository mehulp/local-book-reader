import re

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    ACTIVE_VIEWER,
    LIVE_VIEWERS,
    active_viewer,
    open_book,
    reader_tab,
    shelf_card,
)


def test_a_card_shows_the_cover_title_author_and_page_count(page: Page, library, serve):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf", pages=3)

    page.goto(serve())

    card = shelf_card(page, "Kim")
    expect(card.locator(".book-title")).to_have_text("Kim")
    expect(card.locator(".book-author")).to_have_text("Rudyard Kipling")
    expect(card.locator(".book-pages")).to_have_text("3 pages")
    cover = card.locator("img.book-cover")
    expect(cover).to_have_attribute("src", re.compile(r"/cover$"))
    cover.scroll_into_view_if_needed()
    page.wait_for_function("img => img.complete && img.naturalWidth > 0", arg=cover.element_handle())


def test_a_card_whose_page_count_is_not_known_yet_shows_no_page_count(
    page: Page, library, serve, locked_when_inspected
):
    locked_when_inspected.add(library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf", pages=3))

    page.goto(serve())

    card = shelf_card(page, "Kim")
    expect(card.locator(".book-author")).to_have_text("Rudyard Kipling")
    expect(card.locator(".book-pages")).to_have_count(0)


def test_opening_an_unreadable_book_shows_a_message_not_the_viewer(page: Page, library, serve):
    library.pdf("Fiction/Locked - Someone_100pages.pdf", password="secret")
    library.pdf("Fiction/Kim.pdf", text="Kim")

    page.goto(serve())
    card = shelf_card(page, "Locked")
    expect(card.locator(".book-pages")).to_have_text("Can't be opened")
    card.click()

    expect(page.get_by_role("alert")).to_contain_text("This Book can't be opened")
    expect(page.locator(LIVE_VIEWERS)).to_have_count(0)
    page.get_by_role("alert").get_by_role("heading").click(timeout=2000)  # nothing covers it

    # The next readable Book gets a viewer.
    open_book(page, "Kim")
    expect(page.get_by_role("alert")).to_be_hidden()
    first_page = active_viewer(page).locator('.page[data-page-number="1"] .textLayer')
    expect(first_page).to_contain_text("Kim - page 1")

    # And going back to the unreadable Book's tab shows the message, not Kim's pages.
    reader_tab(page, "Locked").click()
    expect(page.get_by_role("alert")).to_be_visible()
    expect(page.locator(ACTIVE_VIEWER)).to_have_count(0)
