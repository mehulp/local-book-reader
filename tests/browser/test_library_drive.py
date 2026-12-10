"""The page when the Library drive isn't plugged in: it says so, and Retry loads the Shelf
once the drive is there."""

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from reader.config import Config
from tests.browser.reader_ui import open_book, shelf_card
from tests.library import SampleLibrary


@pytest.fixture
def missing_root(tmp_path) -> Path:
    return tmp_path / "E drive" / "Pdf books"


@pytest.fixture
def config(missing_root) -> Config:
    return Config(library_root=missing_root)


def missing_drive(page: Page):
    return page.get_by_role("alert").filter(has_text="Library drive not found")


def retry(page: Page):
    return page.get_by_role("button", name="Retry", exact=True)


def test_without_its_drive_the_page_says_so_and_retry_loads_the_shelf(page: Page, missing_root, serve):
    page.goto(serve(wait_for_scan=False))

    expect(missing_drive(page)).to_be_visible()
    expect(missing_drive(page)).to_contain_text(str(missing_root))
    expect(page.get_by_role("region", name="Shelf")).to_be_hidden()

    retry(page).click()  # too soon: still not there
    expect(missing_drive(page)).to_contain_text("Still not found")

    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf")
    retry(page).click()

    expect(shelf_card(page, "Kim")).to_be_visible()
    expect(missing_drive(page)).to_be_hidden()


def come_back_to_the_window(page: Page) -> None:
    """As when the window is shown again: the page checks on the server at once."""
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")


def test_a_drive_unplugged_while_reading_is_noticed_and_retry_starts_afresh(
    page: Page, missing_root, serve, tmp_path
):
    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve())
    open_book(page, "Kim")

    missing_root.rename(tmp_path / "unplugged")
    come_back_to_the_window(page)

    expect(missing_drive(page)).to_be_visible()
    expect(page.get_by_role("region", name="Reader")).to_be_hidden()
    (tmp_path / "unplugged").rename(missing_root)
    retry(page).click()

    expect(missing_drive(page)).to_be_hidden()
    expect(page.get_by_role("tab", name="Kim", exact=True)).to_have_attribute("aria-selected", "true")


def test_reader_data_that_cannot_be_opened_says_so_rather_than_drive_not_found(page: Page, missing_root, serve):
    SampleLibrary(missing_root).pdf("Fiction/Kim.pdf")
    (missing_root / ".reader_state").write_bytes(b"not a folder")

    page.goto(serve(wait_for_scan=False))

    notice = page.get_by_role("alert").filter(has_text="Couldn't open the Library")
    expect(notice).to_be_visible()
    expect(notice).to_contain_text("read-only or full")
    retry(page).click()
    expect(notice).to_contain_text("Still can't open it")


def test_retry_says_when_the_reader_itself_cant_be_reached(page: Page, missing_root, serve):
    page.goto(serve(wait_for_scan=False))
    expect(missing_drive(page)).to_be_visible()
    page.route("**/api/library", lambda route: route.abort())

    retry(page).click()

    expect(missing_drive(page)).to_contain_text("Couldn't reach the reader")
