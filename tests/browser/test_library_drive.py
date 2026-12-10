"""The page when the Library drive isn't plugged in: it says so, and Retry loads the Shelf
once the drive is there."""

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from reader.config import Config
from tests.browser.reader_ui import shelf_card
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
