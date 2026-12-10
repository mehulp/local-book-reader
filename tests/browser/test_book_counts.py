"""How many Books the Shelf holds, as the page shows it: in the Category filter, and in a
line above the Shelf."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import shelf_card
from tests.browser.test_shelf_filters import build, category_filter, search_box, shelf_titles


def book_count(page: Page):
    return page.locator("#shelf-count")


def test_the_category_filter_counts_the_books_in_each_category(page: Page, library, serve):
    build(library)
    page.goto(serve())

    expect(category_filter(page).locator("option")).to_have_text(
        ["All Categories (5)", "Fiction (2)", "Non-fiction (2)", "Uncategorized (1)"]
    )


def test_the_shelf_says_how_many_books_it_shows_out_of_how_many(page: Page, library, serve):
    build(library)
    page.goto(serve())
    expect(book_count(page)).to_have_text("5 Books")

    category_filter(page).select_option("Non-fiction")
    expect(shelf_titles(page)).to_have_text(["Black Friday", "Sapiens"])
    expect(book_count(page)).to_have_text("2 of 5 Books")

    search_box(page).fill("zaidi")
    expect(book_count(page)).to_have_text("1 of 5 Books")

    search_box(page).fill("no such book")
    expect(book_count(page)).to_have_text("0 of 5 Books")


def test_one_book_is_one_book(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf")
    page.goto(serve())

    expect(book_count(page)).to_have_text("1 Book")
    expect(category_filter(page).locator("option")).to_have_text(["All Categories (1)", "Fiction (1)"])


def test_an_empty_library_shows_no_count(page: Page, library, serve):
    page.goto(serve())

    expect(page.locator("#shelf-status")).to_have_text("No Books found in the Library.")
    expect(book_count(page)).to_be_hidden()


def test_a_rescan_updates_the_counts_without_rebuilding_the_category_list(page: Page, library, serve):
    build(library)
    page.goto(serve())
    category_filter(page).select_option("Fiction")
    expect(book_count(page)).to_have_text("2 of 5 Books")
    category_filter(page).evaluate("select => { select.options[1].dataset.marked = 'yes'; }")
    library.pdf("Fiction/Shogun - James Clavell.pdf")

    page.get_by_role("button", name="Rescan", exact=True).click()

    expect(shelf_card(page, "Shogun")).to_be_visible()
    expect(book_count(page)).to_have_text("3 of 6 Books")
    expect(category_filter(page).locator("option")).to_have_text(
        ["All Categories (6)", "Fiction (3)", "Non-fiction (2)", "Uncategorized (1)"]
    )
    expect(category_filter(page).locator("option[data-marked]")).to_have_count(1)  # the same options
    expect(category_filter(page)).to_have_value("Fiction")
