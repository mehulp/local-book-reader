"""Organising the Library on disk, seen from the reader."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import active_viewer, open_book, reader_tab, tab_titles
from tests.browser.test_reading_position import (
    PAGE_TOP_ON_SCREEN,
    record_saves,
    scroll_to,
    viewer_eval,
    wait_for_save,
    wait_until_page_top_is,
)


def test_a_file_replaced_in_place_reopens_in_its_tab_at_the_old_place(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=20, text="a poor scan")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Kim")
    scroll_to(page, 6, 0.5)
    page_6_top = viewer_eval(page, PAGE_TOP_ON_SCREEN, 6)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 6)

    library.pdf("Fiction/Kim.pdf", pages=20, text="a better scan")
    page.goto(serve())  # the next launch scans the Library again

    expect(reader_tab(page, "Kim")).to_have_attribute("aria-selected", "true")  # restored
    assert tab_titles(page) == ["Shelf", "Kim"]
    wait_until_page_top_is(page, 6, page_6_top)
    expect(active_viewer(page).locator('.page[data-page-number="6"] .textLayer')).to_contain_text(
        "a better scan - page 6"
    )
