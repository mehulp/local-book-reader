"""The Shelf as a list: a table of Books beside the cards, sortable, remembered (#26)."""

import re

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import reader_tab


def build(library):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    library.pdf("Fiction/Shogun - James Clavell.pdf", pages=12)
    library.pdf("Non-fiction/Sapiens - Yuval Noah Harari.pdf", pages=5)
    library.copy("Non-fiction/Sapiens - Yuval Noah Harari.pdf", "Classics/Sapiens - Yuval Noah Harari.pdf")
    library.pdf("Loose Book.pdf", pages=7)
    library.pdf("Fiction/Locked - Somebody.pdf", password="secret")


def switch_to(page: Page, view: str) -> None:
    page.get_by_role("button", name=view, exact=True).click()


def shelf_table(page: Page):
    return page.get_by_role("table", name="Shelf")


def column(page: Page, heading: str) -> list[str]:
    """The text in one column of the list, row by row."""
    headings = shelf_table(page).get_by_role("columnheader").all_inner_texts()
    index = next(i for i, text in enumerate(headings) if text.strip().startswith(heading))
    return [row.locator("td, th").nth(index).inner_text().strip() for row in body_rows(page).all()]


def body_rows(page: Page):
    return shelf_table(page).locator("tbody tr")


def test_the_cards_are_the_default_and_the_list_shows_every_book_with_its_details(page: Page, library, serve):
    build(library)
    page.goto(serve())
    expect(page.locator("#books .book")).to_have_count(5)
    expect(page.get_by_role("button", name="Cards", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(shelf_table(page)).to_be_hidden()

    switch_to(page, "List")

    expect(page.get_by_role("button", name="List", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#books")).to_be_hidden()
    expect(body_rows(page)).to_have_count(5)
    expect(shelf_table(page).get_by_role("columnheader")).to_have_text(
        ["Cover", "Title", "Author", "Category", "Pages", ""]
    )
    assert column(page, "Title") == ["Kim", "Locked", "Loose Book", "Sapiens", "Shogun"]  # the Shelf's usual order
    assert column(page, "Author") == ["Rudyard Kipling", "Somebody", "", "Yuval Noah Harari", "James Clavell"]
    assert column(page, "Category") == ["Fiction", "Fiction", "Uncategorized", "Classics · Non-fiction", "Fiction"]
    assert column(page, "Pages") == ["3", "Can't be opened", "7", "5", "12"]
    expect(body_rows(page).first.locator("img.list-cover")).to_have_attribute("loading", "lazy")


def test_a_book_opens_from_the_list(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")

    shelf_table(page).get_by_role("button", name="Shogun", exact=True).click()

    expect(reader_tab(page, "Shogun")).to_have_attribute("aria-selected", "true")


def sort_by(page: Page, heading: str) -> None:
    shelf_table(page).get_by_role("button", name=heading, exact=True).click()


def sort_state(page: Page, heading: str):
    return shelf_table(page).get_by_role("columnheader").filter(has_text=re.compile(f"^{heading}"))


def test_clicking_a_heading_sorts_the_list_and_clicking_again_reverses_it(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")
    expect(body_rows(page)).to_have_count(5)

    sort_by(page, "Pages")
    assert column(page, "Title") == ["Kim", "Sapiens", "Loose Book", "Shogun", "Locked"]  # unreadable last
    expect(sort_state(page, "Pages")).to_have_attribute("aria-sort", "ascending")

    sort_by(page, "Pages")
    assert column(page, "Title") == ["Shogun", "Loose Book", "Sapiens", "Kim", "Locked"]
    expect(sort_state(page, "Pages")).to_have_attribute("aria-sort", "descending")

    sort_by(page, "Author")
    assert column(page, "Author") == ["James Clavell", "Rudyard Kipling", "Somebody", "Yuval Noah Harari", ""]
    expect(sort_state(page, "Author")).to_have_attribute("aria-sort", "ascending")
    expect(sort_state(page, "Pages")).to_have_attribute("aria-sort", "none")

    sort_by(page, "Title")
    sort_by(page, "Title")
    assert column(page, "Title") == ["Shogun", "Sapiens", "Loose Book", "Locked", "Kim"]


def test_the_chosen_view_comes_back_after_a_reload_but_the_sort_does_not(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")
    sort_by(page, "Pages")

    page.reload()

    expect(body_rows(page)).to_have_count(5)
    expect(page.get_by_role("button", name="List", exact=True)).to_have_attribute("aria-pressed", "true")
    expect(page.locator("#books")).to_be_hidden()
    assert column(page, "Title") == ["Kim", "Locked", "Loose Book", "Sapiens", "Shogun"]

    switch_to(page, "Cards")
    page.reload()
    expect(page.locator("#books .book")).to_have_count(5)
    expect(shelf_table(page)).to_be_hidden()


def test_the_filter_and_search_narrow_the_list_as_they_do_the_cards(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")

    page.get_by_role("combobox", name="Category").select_option("Fiction")
    expect(body_rows(page)).to_have_count(3)
    page.get_by_role("searchbox", name="Search the Shelf").fill("kipling")

    expect(body_rows(page)).to_have_count(1)
    assert column(page, "Title") == ["Kim"]
    expect(page.locator("#shelf-count")).to_have_text("1 of 5 Books")


def test_continue_reading_stays_as_cards_above_the_list(page: Page, library, serve):
    build(library)
    base_url = serve()
    kim = next(b for b in page.request.get(f"{base_url}/api/books").json()["books"] if b["title"] == "Kim")
    position = {"format": "pdf", "locator": {"type": "page", "value": 2}, "zoom": "auto", "scroll_ratio": 0,
                "writer": "test", "sequence": 1}
    assert page.request.put(f"{base_url}{kim['position_url']}", data=position).ok
    page.goto(base_url)

    switch_to(page, "List")

    continue_row = page.get_by_role("region", name="Continue Reading")
    expect(continue_row.get_by_role("button", name=re.compile("^Kim"))).to_be_visible()
    expect(continue_row.locator(".continue-book")).to_have_count(1)


def test_books_found_by_a_rescan_take_their_place_in_the_current_sort(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")
    sort_by(page, "Pages")
    library.pdf("Fiction/Gitanjali - Rabindranath Tagore.pdf", pages=4)

    page.get_by_role("button", name="Rescan", exact=True).click()

    expect(body_rows(page)).to_have_count(6)
    assert column(page, "Title") == ["Kim", "Gitanjali", "Sapiens", "Loose Book", "Shogun", "Locked"]


def test_a_book_is_deleted_from_its_row(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")

    shelf_table(page).get_by_role("button", name="Delete Shogun", exact=True).click()
    page.get_by_role("dialog", name="Delete Shogun?").get_by_role("button", name="Move to Deleted").click()

    expect(body_rows(page)).to_have_count(4)
    assert "Shogun" not in column(page, "Title")
