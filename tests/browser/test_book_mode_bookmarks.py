"""The Bookmarks panel in Book Mode (#73): which page "Bookmark this page" saves, jumping
to a Bookmark's Spread, and Notes."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    bookmark,
    bookmark_rows,
    book_mode_button,
    bookmarks_panel,
    enter_book_mode,
    open_bookmarks_panel,
    save_reading_position,
    shelf_card,
    book_titled,
    shows,
    spread,
)
from tests.browser.test_book_mode import TALL, open_at, wait_for_page


def add_button(page: Page):
    return bookmarks_panel(page).get_by_role("button", name="Bookmark this page")


def page_choice(page: Page, name: str):
    return bookmarks_panel(page).get_by_role("radio", name=name)


def field(page: Page, name: str):
    return bookmarks_panel(page).get_by_role("textbox", name=name)


def save(page: Page) -> None:
    bookmarks_panel(page).get_by_role("button", name="Save").click()


def reading(page: Page, library, serve, number: int, **options) -> str:
    base_url = open_at(page, library, serve, number, **options)
    enter_book_mode(page)
    open_bookmarks_panel(page)
    return base_url


def test_with_two_pages_the_left_one_is_bookmarked_though_the_right_one_was_open(page: Page, library, serve):
    reading(page, library, serve, 5)
    shows(page, "Pages 4–5 of 12")

    add_button(page).click()

    expect(page_choice(page, "Left, page 4")).to_be_checked()
    expect(field(page, "Label")).to_have_value("Page 4")
    save(page)
    expect(bookmark_rows(page)).to_have_count(1)
    expect(bookmark_rows(page).get_by_role("button", name="Page 4, page 4")).to_be_visible()


def test_the_right_page_can_be_chosen(page: Page, library, serve):
    reading(page, library, serve, 4)
    add_button(page).click()

    page_choice(page, "Right, page 5").check()

    expect(field(page, "Label")).to_have_value("Page 5")
    save(page)
    expect(bookmark_rows(page).get_by_role("button", name="Page 5, page 5")).to_be_visible()


def test_a_label_typed_is_kept_when_the_other_page_is_chosen(page: Page, library, serve):
    reading(page, library, serve, 4)
    add_button(page).click()
    field(page, "Label").fill("The lama")

    page_choice(page, "Right, page 5").check()

    save(page)
    expect(bookmark_rows(page).get_by_role("button", name="The lama, page 5")).to_be_visible()


def test_a_page_alone_has_no_choice(page: Page, library, serve):
    reading(page, library, serve, 1)
    shows(page, "Page 1 of 12")

    add_button(page).click()

    expect(field(page, "Label")).to_have_value("Page 1")
    expect(bookmarks_panel(page).get_by_role("radio")).to_have_count(0)


def test_one_page_at_a_time_has_no_choice_and_document_mode_has_none_either(page: Page, library, serve):
    reading(page, library, serve, 5, viewport=TALL)
    add_button(page).click()
    expect(field(page, "Label")).to_have_value("Page 5")
    expect(bookmarks_panel(page).get_by_role("radio")).to_have_count(0)
    bookmarks_panel(page).get_by_role("button", name="Cancel").click()

    book_mode_button(page).click()
    add_button(page).click()

    expect(field(page, "Label")).to_have_value("Page 5")
    expect(bookmarks_panel(page).get_by_role("radio")).to_have_count(0)


def test_jumping_to_a_bookmark_shows_its_spread_and_document_mode_agrees(page: Page, library, serve):
    base_url = open_at(page, library, serve, 4)
    bookmark(page, base_url, "Kim", 9, "The River")
    enter_book_mode(page)
    open_bookmarks_panel(page)

    bookmarks_panel(page).get_by_role("button", name="The River, page 9").click()

    shows(page, "Pages 8–9 of 12")
    book_mode_button(page).click()
    wait_for_page(page, 8)


def test_a_note_is_added_and_edited_and_typing_it_turns_no_pages(page: Page, library, serve):
    reading(page, library, serve, 4)
    add_button(page).click()
    field(page, "Label").fill("The lama")
    field(page, "Note").click()
    page.keyboard.type("a b")
    for key in ("ArrowLeft", "ArrowRight", "Home", "End", "PageDown"):
        page.keyboard.press(key)
    expect(spread(page)).to_have_accessible_name("Pages 4–5 of 12")
    save(page)

    bookmarks_panel(page).get_by_role("button", name="Edit The lama").click()
    expect(field(page, "Note")).to_have_value("a b")
    expect(bookmarks_panel(page).get_by_role("radio")).to_have_count(0)
    field(page, "Note").fill("The River of the Arrow")
    save(page)

    expect(bookmark_rows(page).get_by_role("button", name="The lama, page 4: The River of the Arrow")).to_be_visible()


def test_a_bookmark_jumped_to_before_the_book_has_opened_is_not_lost(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=12, text="Kim")
    base_url = serve()
    save_reading_position(page, base_url, book_titled(page, base_url, "Kim"), 4)
    bookmark(page, base_url, "Kim", 9, "The River")
    held = []
    page.route("**/web/viewer.mjs", lambda route: held.append(route))  # the viewer can't start
    page.goto(base_url)
    with page.expect_request("**/web/viewer.mjs"):
        shelf_card(page, "Kim").click()
    book_mode_button(page).click()  # asked for, but there is no viewer to cover yet
    open_bookmarks_panel(page)

    bookmarks_panel(page).get_by_role("button", name="The River, page 9").click()
    held[0].continue_()

    shows(page, "Pages 8–9 of 12")


def test_a_bookmark_taken_as_a_page_turns_is_of_the_spread_turned_to(page: Page, library, serve):
    reading(page, library, serve, 4)
    shows(page, "Pages 4–5 of 12")  # drawn again beside the panel, so the next turn curls

    # In one task, so the leaf is certainly still in the air when the button is pressed.
    page.evaluate(
        """() => {
            window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
            document.getElementById("bookmark-page").click();
        }"""
    )

    expect(page_choice(page, "Left, page 6")).to_be_checked()
    shows(page, "Pages 6–7 of 12")
