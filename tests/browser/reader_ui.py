"""How browser tests find their way around the reader: the Shelf, its cards, the Reader
Tabs, the viewer of the active tab, and its Bookmarks panel."""

import re

from playwright.sync_api import FrameLocator, Locator, Page, expect

ACTIVE_VIEWER = "iframe.viewer:not([hidden])"
LIVE_VIEWERS = "iframe.viewer"


def shelf_card(page: Page, title: str) -> Locator:
    return page.locator("#books").get_by_role("button", name=re.compile(f"^{re.escape(title)}"))


def active_viewer(page: Page) -> FrameLocator:
    return page.frame_locator(ACTIVE_VIEWER)


def open_book(page: Page, title: str) -> FrameLocator:
    """Click the Book's card on the Shelf, from wherever the reader is, and wait for its
    viewer to lay out its pages."""
    show_shelf(page)
    shelf_card(page, title).click()
    viewer = active_viewer(page)
    expect(viewer.locator('.page[data-page-number="1"]')).to_be_attached()
    return viewer


def show_shelf(page: Page) -> None:
    page.get_by_role("tab", name="Shelf", exact=True).click()


def reader_tab(page: Page, title: str) -> Locator:
    return page.get_by_role("tab", name=title, exact=True)


def close_book(page: Page, title: str) -> None:
    page.get_by_role("button", name=f"Close {title}", exact=True).click()


def tab_titles(page: Page) -> list[str]:
    return page.get_by_role("tablist", name="Reader Tabs").get_by_role("tab").all_inner_texts()


def continue_reading(page: Page) -> Locator:
    return page.get_by_role("region", name="Continue Reading")


def continue_card(page: Page, title: str) -> Locator:
    return continue_reading(page).get_by_role("button", name=re.compile(f"^{re.escape(title)}"))


def save_reading_position(page: Page, base_url: str, book: dict, page_number: int, scroll_ratio: float = 0.0) -> None:
    """Save a Reading Position for the Book (as the Shelf's API lists it), as a page
    would, before the test opens the reader."""
    position = {
        "format": "pdf",
        "locator": {"type": "page", "value": page_number},
        "zoom": "auto",
        "scroll_ratio": scroll_ratio,
        "writer": "test",
        "sequence": 1,
    }
    assert page.request.put(f"{base_url}{book['position_url']}", data=position).ok


def bookmarks_panel(page: Page) -> Locator:
    return page.get_by_role("complementary", name="Bookmarks")


def open_bookmarks_panel(page: Page) -> None:
    page.get_by_role("button", name="Bookmarks", exact=True).click()
    expect(bookmarks_panel(page)).to_be_visible()


def bookmark_rows(page: Page) -> Locator:
    return bookmarks_panel(page).get_by_role("listitem")
