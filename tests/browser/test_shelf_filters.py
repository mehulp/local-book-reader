"""Narrowing the Shelf down from the page: a Category, a search, or both."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import shelf_card, show_shelf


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

    category_filter(page).select_option(value="")
    search_box(page).fill("game of thrones")
    expect(shelf_titles(page)).to_have_text(["A Game of Thrones"])

    search_box(page).fill("")
    expect(shelf_titles(page)).to_have_count(5)


def test_the_category_filter_lists_the_categories(page: Page, library, serve):
    build(library)
    page.goto(serve())

    expect(category_filter(page).locator("option")).to_have_text(
        ["All Categories (5)", "Fiction (2)", "Non-fiction (2)", "Uncategorized (1)"]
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
        ["All Categories (7)", "Fiction (3)", "Non-fiction (2)", "Poetry (1)", "Uncategorized (1)"]
    )


def test_a_book_found_while_the_tabs_are_still_restoring_does_not_get_a_second_tab(page: Page, library, serve):
    build(library)
    base_url = serve()
    books = {book["title"]: book["book_id"] for book in page.request.get(f"{base_url}/api/books").json()["books"]}
    tab_set = {"book_ids": [books["Kim"], books["Sapiens"]], "active": books["Kim"], "writer": "test", "sequence": 1}
    assert page.request.put(f"{base_url}/api/reader-tabs", data=tab_set).ok
    held = []

    def hold_the_tab_set(route):
        if route.request.method == "GET" and not held:
            held.append(route)
        else:
            route.continue_()

    page.route("**/api/reader-tabs", hold_the_tab_set)
    page.goto(base_url)
    search_box(page).fill("kim")
    page.wait_for_timeout(500)  # well past the pause after typing

    expect(shelf_card(page, "Kim")).to_have_count(0)  # not clickable before the tabs are known
    held[0].continue_()
    tabs = page.get_by_role("tablist", name="Reader Tabs").get_by_role("tab")
    expect(tabs).to_have_text(["Shelf", "Kim", "Sapiens"])
    show_shelf(page)
    shelf_card(page, "Kim").click()
    expect(tabs).to_have_text(["Shelf", "Kim", "Sapiens"])


def test_an_older_list_of_categories_arriving_late_is_ignored(page: Page, library, serve):
    build(library)
    base_url = serve()
    library.pdf("Poetry/Gitanjali.pdf")
    stale = []

    def answer_the_first_late(route):
        if not stale:
            stale.append((route, route.fetch()))  # as it was before the Rescan
        else:
            route.continue_()

    page.route("**/api/categories", answer_the_first_late)
    page.goto(base_url)
    expect(shelf_titles(page)).to_have_count(5)
    page.get_by_role("button", name="Rescan", exact=True).click()
    expect(category_filter(page).locator("option")).to_contain_text(["Poetry (1)"])
    category_filter(page).select_option("Poetry")

    route, response = stale[0]
    route.fulfill(response=response)
    page.wait_for_timeout(300)

    expect(category_filter(page)).to_have_value("Poetry")
    expect(shelf_titles(page)).to_have_text(["Gitanjali"])


def test_the_category_list_is_left_alone_when_a_scan_does_not_change_it(page: Page, library, serve):
    build(library)
    page.goto(serve())
    expect(category_filter(page).locator("option")).to_have_count(4)
    category_filter(page).evaluate("select => { select.options[1].dataset.marked = 'yes'; }")
    library.pdf("Fiction/Shogun.pdf")

    page.get_by_role("button", name="Rescan", exact=True).click()
    expect(shelf_card(page, "Shogun")).to_be_visible()

    expect(category_filter(page).locator("option[data-marked]")).to_have_count(1)  # the same options, not rebuilt
