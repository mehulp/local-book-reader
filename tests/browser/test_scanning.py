"""The Shelf while the Library is scanned: progress as it goes, new Books when it's done,
and a Rescan on request."""

import re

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


def test_a_cover_read_by_a_later_scan_replaces_the_placeholder(page: Page, library, serve, locked_when_inspected):
    locked_when_inspected.add(library.pdf("Fiction/Kim.pdf", page_size=(300, 300)))
    page.goto(serve())
    cover = shelf_card(page, "Kim").locator("img.book-cover")
    page.wait_for_function("img => img.complete && img.naturalHeight === 420", arg=cover.element_handle())  # placeholder
    locked_when_inspected.clear()

    rescan_button(page).click()

    # Looked up afresh each time: the Shelf's cards are rebuilt when it reloads.
    page.wait_for_function(
        """() => {
            const img = document.querySelector("#books img.book-cover");
            return img.complete && img.naturalHeight === 300;
        }"""
    )


def test_a_status_that_fails_to_load_is_asked_again(page: Page, library, serve, held_fingerprints):
    held_fingerprints.paths.add(library.pdf("Fiction/Kim.pdf"))
    failures = []

    def fail_once(route):
        if not failures:
            failures.append(route.request.url)
            route.abort()
        else:
            route.continue_()

    page.route("**/api/scan-status", fail_once)
    page.goto(serve(wait_for_scan=False))
    held_fingerprints.wait_until_reached()

    expect(scan_status(page)).to_contain_text("of 1")
    expect(page.locator("#shelf-status")).not_to_contain_text("No Books")
    held_fingerprints.release()
    expect(shelf_card(page, "Kim")).to_be_visible()
    assert len(failures) == 1


def scan_notice(page: Page):
    return page.locator("#scan-notice")


def test_a_rescan_names_the_books_it_added_until_closed(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())
    expect(shelf_card(page, "Kim")).to_be_visible()
    library.pdf("Fiction/Shogun - James Clavell.pdf")
    library.pdf("Non-fiction/Dune.pdf")

    rescan_button(page).click()

    expect(scan_notice(page)).to_be_visible()
    expect(scan_notice(page)).to_contain_text("2 Books added")
    expect(scan_notice(page).locator("li")).to_have_text(["Dune", "Shogun"])  # Titles only, no Author
    page.wait_for_timeout(1500)
    expect(scan_notice(page)).to_be_visible()  # it stays until closed
    scan_notice(page).get_by_role("button", name="Close", exact=True).click()
    expect(scan_notice(page)).to_be_hidden()


def test_a_rescan_that_finds_nothing_says_so(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())
    expect(shelf_card(page, "Kim")).to_be_visible()

    rescan_button(page).click()

    expect(scan_notice(page)).to_have_text(re.compile("No new Books found"))
    expect(scan_notice(page).locator("li")).to_have_count(0)


def test_each_rescan_reports_only_its_own_books(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())
    expect(shelf_card(page, "Kim")).to_be_visible()
    library.pdf("Fiction/Shogun.pdf")
    rescan_button(page).click()
    expect(scan_notice(page).locator("li")).to_have_text(["Shogun"])
    expect(scan_notice(page)).to_contain_text("1 Book added")
    library.pdf("Fiction/Dune.pdf")

    rescan_button(page).click()

    expect(scan_notice(page).locator("li")).to_have_text(["Dune"])
    expect(scan_notice(page).get_by_role("button", name="Close")).to_have_count(1)


def test_the_scan_at_launch_shows_no_message(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")

    page.goto(serve())

    expect(shelf_card(page, "Shogun")).to_be_visible()
    page.wait_for_timeout(1000)
    expect(scan_notice(page)).to_be_hidden()


def test_a_long_list_of_added_books_scrolls_inside_the_message(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())
    expect(shelf_card(page, "Kim")).to_be_visible()
    for number in range(40):
        library.pdf(f"Fiction/Added Book {number:02}.pdf")

    rescan_button(page).click()

    expect(scan_notice(page)).to_contain_text("40 Books added")
    assert scan_notice(page).bounding_box()["height"] < 300
    assert scan_notice(page).locator("ul").evaluate("list => list.scrollHeight > list.clientHeight")
    assert scan_notice(page).get_by_role("button", name="Close").is_visible()


def test_a_scan_nobody_asked_for_shows_no_message(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve())
    open_book(page, "Kim")
    library.pdf("Fiction/Shogun.pdf")
    assert page.request.post(page.url + "api/rescan").ok  # from another window, say

    show_shelf(page)  # the Shelf checks on the scans when it is shown

    expect(shelf_card(page, "Shogun")).to_be_visible()
    page.wait_for_timeout(1000)
    expect(scan_notice(page)).to_be_hidden()


def test_a_scan_nobody_asked_for_after_a_rescan_shows_no_new_message(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve())
    open_book(page, "Kim")
    show_shelf(page)
    library.pdf("Fiction/Shogun.pdf")
    rescan_button(page).click()
    expect(scan_notice(page).locator("li")).to_have_text(["Shogun"])
    scan_notice(page).get_by_role("button", name="Close", exact=True).click()
    library.pdf("Fiction/Dune.pdf")
    assert page.request.post(page.url + "api/rescan").ok  # from another window, say

    reader_tab_kim = page.get_by_role("tab", name="Kim", exact=True)
    reader_tab_kim.click()
    show_shelf(page)

    expect(shelf_card(page, "Dune")).to_be_visible()
    page.wait_for_timeout(1000)
    expect(scan_notice(page)).to_be_hidden()
