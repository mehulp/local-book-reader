"""The Shelf as a list: a table of Books beside the cards, sortable, remembered (#26)."""

import re

from datetime import UTC, datetime

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import book_titled, continue_card, continue_reading, reader_tab, save_reading_position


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
        ["Cover", "Title", "Author", "Category", "Pages", "Modified", ""]
    )
    assert column(page, "Title") == ["Kim", "Locked", "Loose Book", "Sapiens", "Shogun"]  # the Shelf's usual order
    assert column(page, "Author") == ["Rudyard Kipling", "Somebody", "", "Yuval Noah Harari", "James Clavell"]
    assert column(page, "Category") == ["Fiction", "Fiction", "Uncategorized", "Classics · Non-fiction", "Fiction"]
    assert column(page, "Pages") == ["3", "Can't be opened", "7", "5", "12"]
    expect(body_rows(page).first.locator("img.list-cover")).to_have_attribute("loading", "lazy")


def test_the_list_shows_when_each_book_was_last_modified_and_sorts_newest_first_by_it(
    page: Page, library, serve
):
    build(library)
    for rel_path, year in [
        ("Fiction/Kim - Rudyard Kipling.pdf", 2021),
        ("Fiction/Shogun - James Clavell.pdf", 2024),
        ("Non-fiction/Sapiens - Yuval Noah Harari.pdf", 2019),
        ("Classics/Sapiens - Yuval Noah Harari.pdf", 2019),
        ("Loose Book.pdf", 2023),
        ("Fiction/Locked - Somebody.pdf", 2022),
    ]:
        library.dated(rel_path, datetime(year, 6, 15, 12, tzinfo=UTC))
    page.goto(serve())
    switch_to(page, "List")
    expect(body_rows(page)).to_have_count(5)
    assert [text[-4:] for text in column(page, "Modified")] == ["2021", "2022", "2023", "2019", "2024"]

    sort_by(page, "Modified")
    assert column(page, "Title") == ["Shogun", "Loose Book", "Locked", "Kim", "Sapiens"]  # newest first
    expect(sort_state(page, "Modified")).to_have_attribute("aria-sort", "descending")

    sort_by(page, "Modified")
    assert column(page, "Title") == ["Sapiens", "Kim", "Locked", "Loose Book", "Shogun"]
    expect(sort_state(page, "Modified")).to_have_attribute("aria-sort", "ascending")

    sort_by(page, "Title")  # another column starts the way it always did
    expect(sort_state(page, "Modified")).to_have_attribute("aria-sort", "none")
    assert column(page, "Title") == ["Kim", "Locked", "Loose Book", "Sapiens", "Shogun"]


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
    save_reading_position(page, base_url, book_titled(page, base_url, "Kim"), 2)
    page.goto(base_url)

    switch_to(page, "List")

    expect(continue_card(page, "Kim")).to_be_visible()
    expect(continue_reading(page).locator(".continue-book")).to_have_count(1)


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


def test_the_keyboard_reaches_each_row_and_enter_opens_its_book(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")
    sort_by(page, "Pages")  # focus is now on the Pages heading

    page.keyboard.press("Tab")  # the Modified heading
    page.keyboard.press("Tab")  # past the last heading, to the first row's Title
    expect(shelf_table(page).get_by_role("button", name="Kim", exact=True)).to_be_focused()
    page.keyboard.press("Tab")  # its Finished toggle (#35)
    expect(shelf_table(page).get_by_role("button", name="Mark as Finished: Kim", exact=True)).to_be_focused()
    page.keyboard.press("Tab")  # its Delete button
    expect(shelf_table(page).get_by_role("button", name="Delete Kim", exact=True)).to_be_focused()
    page.keyboard.press("Tab")
    expect(shelf_table(page).get_by_role("button", name="Sapiens", exact=True)).to_be_focused()
    page.keyboard.press("Enter")

    expect(reader_tab(page, "Sapiens")).to_have_attribute("aria-selected", "true")


def test_a_list_with_nothing_to_show_shows_no_headings(page: Page, library, serve):
    build(library)
    page.goto(serve())
    switch_to(page, "List")

    page.get_by_role("searchbox", name="Search the Shelf").fill("no such book")

    expect(page.locator("#shelf-status")).to_have_text("No Books match.")
    expect(page.locator("#book-table")).not_to_be_visible()
