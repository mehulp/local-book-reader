"""Choosing the Library Root from Settings (#27), on the Shelf or when the Library drive
isn't found: paste a folder or Browse… for one, see what's wrong with it, and save it for
the next start."""

from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from reader.config import Config, load_config
from tests.browser.reader_ui import shelf_card
from tests.library import SampleLibrary


@pytest.fixture
def other_library(tmp_path: Path) -> SampleLibrary:
    library = SampleLibrary(tmp_path / "F drive" / "Pdf books")
    library.pdf("Fiction/Kim.pdf")
    return library


def settings(page: Page):
    return page.get_by_role("dialog", name="Settings")


def open_settings(page: Page):
    page.get_by_role("button", name="Settings", exact=True).click()
    expect(settings(page)).to_be_visible()
    return settings(page)


def folder_box(page: Page):
    return settings(page).get_by_role("textbox", name="Library folder")


def save_button(page: Page):
    return settings(page).get_by_role("button", name="Save", exact=True)


def test_settings_show_the_library_root_and_save_a_pasted_folder_for_the_next_start(
    page: Page, library, config, config_file, other_library, serve
):
    library.pdf("Fiction/Shogun.pdf")
    page.goto(serve())

    open_settings(page)
    expect(settings(page)).to_contain_text(f"In use: {config.library_root}")
    folder_box(page).fill(f'"{other_library.root}"')  # as Explorer's "Copy as path" gives it
    expect(settings(page).get_by_role("status")).to_contain_text("Reading Positions")  # it has no reader data
    save_button(page).click()

    expect(settings(page)).to_contain_text(
        f"Saved. Close and reopen Local Book Reader to open the Library at {other_library.root}."
    )
    expect(settings(page)).to_contain_text(f"In use: {config.library_root}")
    assert load_config(config_file).library_root == other_library.root
    settings(page).get_by_role("button", name="Close", exact=True).click()
    expect(shelf_card(page, "Shogun")).to_be_visible()  # still the Library in use

    page.reload()
    open_settings(page)
    expect(settings(page)).to_contain_text(f"Library at {other_library.root}")  # still waiting for a relaunch


def test_a_folder_that_isnt_there_is_refused_and_nothing_is_saved(page: Page, library, config_file, tmp_path, serve):
    library.pdf("Fiction/Kim.pdf")
    before = config_file.read_bytes()
    page.goto(serve())

    open_settings(page)
    folder_box(page).fill(str(tmp_path / "G drive" / "Pdf books"))

    expect(settings(page).get_by_role("alert")).to_contain_text("There's no folder at")
    expect(save_button(page)).to_be_disabled()
    assert config_file.read_bytes() == before


def test_browse_fills_in_the_folder_picked_and_cancelling_changes_nothing(
    page: Page, library, other_library, folder_picker, serve
):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve(folder_picker=folder_picker))
    open_settings(page)
    browse = settings(page).get_by_role("button", name="Browse…")

    folder_picker.chosen = other_library.root
    browse.click()
    expect(folder_box(page)).to_have_value(str(other_library.root))

    folder_picker.chosen = None
    browse.click()
    expect(browse).to_be_enabled()  # the picker has closed
    assert folder_picker.opened == 2
    expect(folder_box(page)).to_have_value(str(other_library.root))
    expect(save_button(page)).to_be_enabled()


def test_without_a_folder_picker_there_is_no_browse(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())

    open_settings(page)

    expect(folder_box(page)).to_be_visible()
    expect(settings(page).get_by_role("button", name="Browse…")).to_be_hidden()


class TestWhenTheLibraryDriveIsntFound:
    @pytest.fixture
    def config(self, tmp_path) -> Config:
        return Config(library_root=tmp_path / "E drive" / "Pdf books")

    def test_another_folder_can_be_chosen_from_there(self, page: Page, config, config_file, other_library, serve):
        page.goto(serve(wait_for_scan=False))
        missing = page.get_by_role("alert").filter(has_text="Library drive not found")

        missing.get_by_role("button", name="Choose another folder…").click()
        expect(settings(page)).to_contain_text(f"In use: {config.library_root}")
        folder_box(page).fill(str(other_library.root))
        save_button(page).click()

        expect(settings(page)).to_contain_text("Close and reopen Local Book Reader")
        assert load_config(config_file).library_root == other_library.root
