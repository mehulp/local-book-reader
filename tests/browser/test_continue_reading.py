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
from tests.browser.test_reading_position import PAGE_TOP_ON_SCREEN, scroll_to, viewer_eval, wait_until_page_top_is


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
    expect(page.locator("#books").get_by_role("button")).to_have_count(1)
    expect(continue_reading(page)).to_be_hidden()

    open_book(page, "Kim")
    show_shelf(page)
    page.wait_for_timeout(500)
    expect(continue_reading(page)).to_be_hidden()

    page.reload()
    expect(page.locator("#books").get_by_role("button")).to_have_count(1)
    expect(continue_reading(page)).to_be_hidden()
