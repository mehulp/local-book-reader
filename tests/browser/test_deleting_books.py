"""Deleting a Book from the page: from its card or its Reader Tab, after a confirmation
naming exactly where each Book File goes, with Undo (ADR 0006)."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import open_book, reader_tab, shelf_card, tab_titles


def build(library):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    library.pdf("Fiction/Shogun - James Clavell.pdf")


def confirmation(page: Page):
    return page.get_by_role("dialog", name="Delete Kim?")


def test_deleting_from_a_card_shows_the_exact_paths_and_cancel_changes_nothing(page: Page, library, serve):
    build(library)
    page.goto(serve())

    page.get_by_role("button", name="Delete Kim", exact=True).click()

    expect(confirmation(page)).to_be_visible()
    expect(confirmation(page).get_by_role("listitem")).to_have_text(
        ["Fiction/Kim - Rudyard Kipling.pdf → Deleted/Kim - Rudyard Kipling.pdf"]
    )
    confirmation(page).get_by_role("button", name="Cancel").click()
    expect(confirmation(page)).to_be_hidden()
    expect(shelf_card(page, "Kim")).to_be_visible()
    assert (library.root / "Fiction/Kim - Rudyard Kipling.pdf").is_file()


def test_a_book_deleted_from_its_card_leaves_the_shelf_and_undo_brings_it_back(page: Page, library, serve):
    build(library)
    page.goto(serve())

    page.get_by_role("button", name="Delete Kim", exact=True).click()
    confirmation(page).get_by_role("button", name="Move to Deleted").click()

    expect(shelf_card(page, "Kim")).to_have_count(0)
    assert (library.root / "Deleted/Kim - Rudyard Kipling.pdf").is_file()
    notice = page.locator("#move-notice")
    expect(notice).to_contain_text("Moved Kim to Deleted.")

    notice.get_by_role("button", name="Undo").click()

    expect(shelf_card(page, "Kim")).to_be_visible()
    expect(notice).to_be_hidden()
    assert (library.root / "Fiction/Kim - Rudyard Kipling.pdf").is_file()


def test_a_book_deleted_from_its_reader_tab_closes_the_tab(page: Page, library, serve):
    build(library)
    page.goto(serve())
    open_book(page, "Shogun")
    open_book(page, "Kim")

    page.get_by_role("button", name="Delete Book", exact=True).click()
    expect(confirmation(page)).to_be_visible()
    confirmation(page).get_by_role("button", name="Move to Deleted").click()

    expect(reader_tab(page, "Kim")).to_have_count(0)
    expect(page.get_by_role("tab", name="Shelf", exact=True)).to_have_attribute("aria-selected", "true")
    expect(shelf_card(page, "Kim")).to_have_count(0)
    assert tab_titles(page) == ["Shelf", "Shogun"]
    expect(page.get_by_role("button", name="Delete Book", exact=True)).to_be_hidden()


def test_a_move_that_fails_says_why_and_changes_nothing(page: Page, library, serve):
    build(library)
    page.goto(serve())
    page.get_by_role("button", name="Delete Kim", exact=True).click()
    expect(confirmation(page)).to_be_visible()
    (library.root / "Fiction/Kim - Rudyard Kipling.pdf").rename(library.root / "Kim elsewhere.pdf")

    confirmation(page).get_by_role("button", name="Move to Deleted").click()

    expect(confirmation(page).get_by_role("alert")).to_contain_text("Nothing was moved")
    assert not (library.root / "Deleted").exists()


def test_moved_books_can_be_undone_after_a_reload(page: Page, library, serve):
    build(library)
    page.goto(serve())
    page.get_by_role("button", name="Delete Kim", exact=True).click()
    confirmation(page).get_by_role("button", name="Move to Deleted").click()
    expect(shelf_card(page, "Kim")).to_have_count(0)

    page.reload()
    page.get_by_role("button", name="Moved Books", exact=True).click()
    panel = page.get_by_role("dialog", name="Moved Books")
    expect(panel.get_by_role("listitem")).to_have_count(1)
    expect(panel.get_by_role("listitem")).to_contain_text("Kim")
    expect(panel.get_by_role("listitem")).to_contain_text("Deleted/Kim - Rudyard Kipling.pdf")
    panel.get_by_role("button", name="Undo moving Kim").click()

    expect(panel.get_by_role("listitem")).to_have_count(0)
    expect(panel).to_contain_text("Nothing to undo.")
    panel.get_by_role("button", name="Close").click()
    expect(shelf_card(page, "Kim")).to_be_visible()
