"""Narrowing the Shelf down from the page: a Category, a search, or both."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import shelf_card


def shelf_titles(page: Page):
    return page.locator("#books .book-title")


def category_filter(page: Page):
    return page.get_by_role("combobox", name="Category")


def search_box(page: Page):
    return page.get_by_role("searchbox", name="Search the Shelf")


def build(library):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf", pages=3)
    library.pdf("Fiction/Game of Thrones/A Game of Thrones - George R R Martin.pdf")
    library.pdf("Non-fiction/Hussain Zaidi/Black Friday - S Hussain Zaidi.pdf")
    library.pdf("Non-fiction/Sapiens - Yuval Noah Harari.pdf")
    library.pdf("Loose Book.pdf")


def test_choosing_a_category_and_typing_a_search_narrows_the_shelf(page: Page, library, serve):
    build(library)
    page.goto(serve())
    expect(shelf_titles(page)).to_have_count(5)

    category_filter(page).select_option("Non-fiction")
    expect(shelf_titles(page)).to_have_text(["Black Friday", "Sapiens"])

    search_box(page).fill("ZAIDI")
    expect(shelf_titles(page)).to_have_text(["Black Friday"])

    category_filter(page).select_option("All Categories")
    search_box(page).fill("game of thrones")
    expect(shelf_titles(page)).to_have_text(["A Game of Thrones"])

    search_box(page).fill("")
    expect(shelf_titles(page)).to_have_count(5)


def test_the_category_filter_lists_the_categories(page: Page, library, serve):
    build(library)
    page.goto(serve())

    expect(category_filter(page).locator("option")).to_have_text(
        ["All Categories", "Fiction", "Non-fiction", "Uncategorized"]
    )


def test_a_search_that_matches_nothing_says_so(page: Page, library, serve):
    build(library)
    page.goto(serve())

    search_box(page).fill("no such book")

    expect(shelf_titles(page)).to_have_count(0)
    expect(page.locator("#shelf-status")).to_have_text("No Books match.")


def test_a_book_found_by_search_opens(page: Page, library, serve):
    build(library)
    page.goto(serve())

    search_box(page).fill("kipling")
    shelf_card(page, "Kim").click()

    expect(page.get_by_role("tab", name="Kim", exact=True)).to_have_attribute("aria-selected", "true")


def test_continue_reading_steps_aside_while_the_shelf_is_narrowed(page: Page, library, serve):
    build(library)
    base_url = serve()
    kim = next(book for book in page.request.get(f"{base_url}/api/books").json()["books"] if book["title"] == "Kim")
    position = {
        "format": "pdf",
        "locator": {"type": "page", "value": 2},
        "zoom": "page-width",
        "scroll_ratio": 0,
        "writer": "test",
        "sequence": 1,
    }
    assert page.request.put(f"{base_url}{kim['position_url']}", data=position).ok
    page.goto(base_url)
    continue_row = page.get_by_role("region", name="Continue Reading")
    expect(continue_row).to_be_visible()

    search_box(page).fill("sapiens")
    expect(shelf_titles(page)).to_have_text(["Sapiens"])
    expect(continue_row).to_be_hidden()

    search_box(page).fill("")
    expect(shelf_titles(page)).to_have_count(5)
    expect(continue_row).to_be_visible()


def test_a_rescan_keeps_the_shelf_narrowed(page: Page, library, serve):
    build(library)
    page.goto(serve())
    search_box(page).fill("martin")
    expect(shelf_titles(page)).to_have_text(["A Game of Thrones"])
    library.pdf("Fiction/Game of Thrones/A Clash of Kings - George R R Martin.pdf")
    library.pdf("Poetry/Gitanjali.pdf")

    page.get_by_role("button", name="Rescan", exact=True).click()

    expect(shelf_titles(page)).to_have_text(["A Clash of Kings", "A Game of Thrones"])
    expect(category_filter(page).locator("option")).to_have_text(
        ["All Categories", "Fiction", "Non-fiction", "Poetry", "Uncategorized"]
    )
