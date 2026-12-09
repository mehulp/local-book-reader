"""The Shelf while the Library is scanned: progress as it goes, new Books when it's done,
and a Rescan on request."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import open_book, shelf_card, show_shelf


def scan_status(page: Page):
    return page.locator("#scan-status")


def rescan_button(page: Page):
    return page.get_by_role("button", name="Rescan", exact=True)


def test_the_shelf_shows_a_running_scan_then_the_books_it_found(page: Page, library, serve, held_fingerprints):
    library.pdf("Fiction/Kim.pdf")
    serve()
    held_fingerprints.paths.add(library.pdf("Fiction/Shogun.pdf"))
    library.pdf("Fiction/Dune.pdf")

    page.goto(serve(wait_for_scan=False))
    held_fingerprints.wait_until_reached()

    expect(shelf_card(page, "Kim")).to_be_visible()  # served at once from what's known
    expect(scan_status(page)).to_contain_text("of 3")
    expect(rescan_button(page)).to_be_disabled()
    expect(shelf_card(page, "Shogun")).to_have_count(0)
    held_fingerprints.release()
    expect(shelf_card(page, "Shogun")).to_be_visible()
    expect(shelf_card(page, "Dune")).to_be_visible()
    expect(scan_status(page)).to_have_text("")
    expect(rescan_button(page)).to_be_enabled()


def test_a_first_launch_says_it_is_looking_rather_than_that_the_library_is_empty(
    page: Page, library, serve, held_fingerprints
):
    held_fingerprints.paths.add(library.pdf("Fiction/Kim.pdf"))

    page.goto(serve(wait_for_scan=False))
    held_fingerprints.wait_until_reached()

    expect(scan_status(page)).to_contain_text("of 1")
    expect(page.locator("#shelf-status")).not_to_contain_text("No Books")
    held_fingerprints.release()
    expect(shelf_card(page, "Kim")).to_be_visible()


def test_rescan_adds_books_put_in_the_library_since_launch(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())
    expect(shelf_card(page, "Kim")).to_be_visible()
    library.pdf("Fiction/Shogun.pdf")

    rescan_button(page).click()

    expect(shelf_card(page, "Shogun")).to_be_visible()
    expect(scan_status(page)).to_have_text("")


def test_an_empty_library_says_so_once_scanned(page: Page, library, serve):
    page.goto(serve())

    expect(page.locator("#shelf-status")).to_have_text("No Books found in the Library.")


def test_a_rescan_keeps_the_open_books(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve())
    open_book(page, "Kim")
    show_shelf(page)
    library.pdf("Fiction/Shogun.pdf")

    rescan_button(page).click()
    expect(shelf_card(page, "Shogun")).to_be_visible()

    expect(page.get_by_role("tab", name="Kim", exact=True)).to_be_visible()
    shelf_card(page, "Shogun").click()
    expect(page.get_by_role("tab", name="Shogun", exact=True)).to_have_attribute("aria-selected", "true")
