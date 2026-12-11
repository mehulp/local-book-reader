"""Marking a Book Finished, from its Reader Tab, its card, its list row or its Continue
Reading card: a "Read" badge, and out of Continue Reading (#35)."""

import re

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import continue_card, continue_reading, open_book, reader_tab, save_reading_position, shelf_card, show_shelf


def build(library, page: Page, serve) -> str:
    """Kim, started (on page 2), and Shogun, never opened. Returns the base URL."""
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    library.pdf("Fiction/Shogun - James Clavell.pdf", pages=3)
    base_url = serve()
    books = {book["title"]: book for book in page.request.get(f"{base_url}/api/books").json()["books"]}
    save_reading_position(page, base_url, books["Kim"], 2)
    return base_url


def read_badge(page: Page, title: str):
    return shelf_card(page, title).get_by_text("Read", exact=True)


def list_row(page: Page, title: str):
    return page.get_by_role("table", name="Shelf").get_by_role("row").filter(
        has=page.get_by_role("rowheader", name=re.compile(f"^{re.escape(title)}\\b"))  # then a badge, if any
    )


def test_a_book_marked_finished_in_its_reader_tab_is_badged_and_leaves_continue_reading(page: Page, library, serve):
    page.goto(build(library, page, serve))
    expect(continue_card(page, "Kim")).to_be_visible()

    open_book(page, "Kim")
    page.get_by_role("button", name="Mark as Finished", exact=True).click()
    expect(page.get_by_role("button", name="Mark as not Finished", exact=True)).to_be_visible()
    show_shelf(page)

    expect(continue_card(page, "Kim")).to_have_count(0)
    expect(read_badge(page, "Kim")).to_be_visible()
    expect(read_badge(page, "Shogun")).to_have_count(0)
    page.get_by_role("button", name="List", exact=True).click()
    expect(list_row(page, "Kim").get_by_text("Read", exact=True)).to_be_visible()

    reader_tab(page, "Kim").click()
    page.get_by_role("button", name="Mark as not Finished", exact=True).click()
    expect(page.get_by_role("button", name="Mark as Finished", exact=True)).to_be_visible()
    show_shelf(page)

    expect(continue_card(page, "Kim")).to_be_visible()
    expect(list_row(page, "Kim").get_by_text("Read", exact=True)).to_have_count(0)


def test_books_are_marked_and_unmarked_from_cards_rows_and_continue_reading_without_a_reload(
    page: Page, library, serve
):
    page.goto(build(library, page, serve))

    continue_reading(page).get_by_role("button", name="Mark as Finished: Kim", exact=True).click()
    expect(continue_card(page, "Kim")).to_have_count(0)
    expect(read_badge(page, "Kim")).to_be_visible()

    page.locator("#books").get_by_role("button", name="Mark as not Finished: Kim", exact=True).click()
    expect(read_badge(page, "Kim")).to_have_count(0)
    expect(continue_card(page, "Kim")).to_be_visible()

    page.get_by_role("button", name="List", exact=True).click()
    list_row(page, "Shogun").get_by_role("button", name="Mark as Finished: Shogun", exact=True).click()
    expect(list_row(page, "Shogun").get_by_text("Read", exact=True)).to_be_visible()
    expect(list_row(page, "Shogun").get_by_role("button", name="Mark as not Finished: Shogun", exact=True)).to_be_attached()


def test_each_toggle_shows_on_hover_and_says_what_it_does(page: Page, library, serve):
    page.goto(build(library, page, serve))
    card_toggle = page.locator("#books").get_by_role("button", name="Mark as Finished: Kim", exact=True)
    continue_toggle = continue_reading(page).get_by_role("button", name="Mark as Finished: Kim", exact=True)

    expect(card_toggle).to_have_css("opacity", "0")
    expect(card_toggle).to_have_text("Mark as Finished")
    shelf_card(page, "Kim").hover()
    expect(card_toggle).to_have_css("opacity", "1")
    expect(continue_toggle).to_have_css("opacity", "0")
    continue_card(page, "Kim").hover()
    expect(continue_toggle).to_have_css("opacity", "1")

    page.get_by_role("button", name="List", exact=True).click()
    row_toggle = list_row(page, "Kim").get_by_role("button", name="Mark as Finished: Kim", exact=True)
    expect(row_toggle).to_have_css("opacity", "0")
    list_row(page, "Kim").hover()
    expect(row_toggle).to_have_css("opacity", "1")
    row_toggle.click()
    expect(list_row(page, "Kim").get_by_role("button", name="Mark as not Finished: Kim")).to_have_text(
        "Mark as not Finished"
    )


def test_the_reader_tab_says_what_is_true_of_a_book_whose_file_was_replaced(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3, text="a poor scan")
    base_url = serve()
    old = page.request.get(f"{base_url}/api/books").json()["books"][0]["book_id"]
    page.goto(base_url)
    open_book(page, "Kim")
    show_shelf(page)

    library.pdf("Fiction/Kim.pdf", pages=3, text="a better scan")
    page.get_by_role("button", name="Rescan", exact=True).click()
    expect(page.locator(f'#books [data-book-id="{old}"]')).to_have_count(0)  # the new Book's card
    page.locator("#books").get_by_role("button", name="Mark as Finished: Kim", exact=True).click()
    expect(read_badge(page, "Kim")).to_be_visible()

    reader_tab(page, "Kim").click()
    expect(page.get_by_role("button", name="Mark as not Finished", exact=True)).to_be_visible()
    page.get_by_role("button", name="Mark as not Finished", exact=True).click()
    expect(page.get_by_role("button", name="Mark as Finished", exact=True)).to_be_visible()
    show_shelf(page)
    expect(read_badge(page, "Kim")).to_have_count(0)


def test_a_restored_tab_says_its_book_is_finished(page: Page, library, serve):
    base_url = build(library, page, serve)
    kim = next(b for b in page.request.get(f"{base_url}/api/books").json()["books"] if b["title"] == "Kim")
    assert page.request.put(f"{base_url}/api/books/{kim['book_id']}/finished").ok
    tabs = {"book_ids": [kim["book_id"]], "active": kim["book_id"], "writer": "test", "sequence": 1}
    assert page.request.put(f"{base_url}/api/reader-tabs", data=tabs).ok

    page.goto(base_url)

    expect(reader_tab(page, "Kim")).to_have_attribute("aria-selected", "true")
    expect(page.get_by_role("button", name="Mark as not Finished", exact=True)).to_be_visible()


# The status filter on the Shelf (#36)


def status_filter(page: Page):
    return page.get_by_role("combobox", name="Reading Status")


def test_the_status_filter_shows_finished_books_and_is_remembered(page: Page, library, serve):
    library.pdf("Non-fiction/Sapiens - Yuval Noah Harari.pdf", pages=3)
    base_url = build(library, page, serve)  # Kim started, Shogun and Sapiens never opened
    shogun = next(b for b in page.request.get(f"{base_url}/api/books").json()["books"] if b["title"] == "Shogun")
    assert page.request.put(f"{base_url}/api/books/{shogun['book_id']}/finished").ok
    page.goto(base_url)
    cards = page.locator("#books .book-title")
    expect(cards).to_have_text(["Kim", "Sapiens", "Shogun"])
    expect(status_filter(page)).to_have_value("")

    status_filter(page).select_option(label="Finished")

    expect(cards).to_have_text(["Shogun"])
    expect(page.locator("#shelf-count")).to_have_text("1 of 3 Books")
    expect(continue_reading(page)).to_be_hidden()  # it steps aside, as for the other filters

    page.reload()
    expect(status_filter(page)).to_have_value("finished")
    expect(cards).to_have_text(["Shogun"])
    expect(page.locator("#shelf-count")).to_have_text("1 of 3 Books")
    page.get_by_role("button", name="List", exact=True).click()
    expect(page.get_by_role("table", name="Shelf").get_by_role("rowheader")).to_have_text([re.compile("^Shogun")])

    status_filter(page).select_option(label="Not started")
    expect(page.get_by_role("table", name="Shelf").get_by_role("rowheader")).to_have_text(["Sapiens"])
    status_filter(page).select_option(label="All")
    expect(page.locator("#shelf-count")).to_have_text("3 Books")
    expect(continue_card(page, "Kim")).to_be_visible()


def remember_status(page: Page, status: str) -> None:
    """As if the reader had picked `status` on an earlier visit."""
    page.add_init_script(f"localStorage.setItem('local-book-reader.status-filter', '{status}')")


def test_continue_reading_never_shows_at_launch_when_a_status_is_remembered(page: Page, library, serve):
    base_url = build(library, page, serve)  # Kim is in Continue Reading
    remember_status(page, "not_started")
    held = []
    page.route("**/api/books?*status=*", lambda route: held.append(route))  # the narrowed Shelf, held back

    with page.expect_request("**/api/books?*status=*"):
        page.goto(base_url)

    expect(continue_reading(page)).to_be_hidden()
    held[0].continue_()
    expect(page.locator("#books .book-title")).to_have_text(["Shogun"])
    expect(continue_reading(page)).to_be_hidden()


def test_an_empty_library_says_so_even_when_a_status_is_remembered(page: Page, library, serve):
    remember_status(page, "finished")

    page.goto(serve())

    expect(page.locator("#shelf-status")).to_have_text("No Books found in the Library.")
