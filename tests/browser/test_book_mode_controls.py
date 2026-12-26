"""Book Mode's window and controls: it fills the window, the controls fade and come back,
and it offers a layout choice, full screen and the Dictionary box."""

import pytest
from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    book_mode,
    book_mode_button,
    bookmarks_panel,
    dictionary_popover,
    enter_book_mode,
    open_book,
    open_bookmarks_panel,
    reader_tab,
    show_shelf,
    shows,
    spread,
)
from tests.browser.test_book_mode import WIDE, open_at
from tests.dictionary import SampleDictionary, Sense

FADES_WITHIN = 8000  # ms: the controls rest after a few seconds


def layout_button(page: Page, name: str):
    return book_mode(page).get_by_role("group", name="Pages shown").get_by_role("button", name=name)


def full_screen_button(page: Page):
    return book_mode(page).get_by_role("button", name="Full screen")


def controls(page: Page):
    return page.locator(".book-controls")


def faded(page: Page) -> None:
    for part in (controls(page), page.locator(".topbar")):
        expect(part).to_have_css("opacity", "0", timeout=FADES_WITHIN)


def showing(page: Page) -> None:
    for part in (controls(page), page.locator(".topbar")):
        expect(part).to_have_css("opacity", "1")


def read(page: Page, library, serve, **served) -> None:
    open_at(page, library, lambda: serve(**served), 4)
    enter_book_mode(page)


def test_book_mode_fills_the_window(page: Page, library, serve):
    read(page, library, serve)

    box = book_mode(page).bounding_box()

    assert (box["x"], box["y"]) == (0, 0)
    assert (box["width"], box["height"]) == (page.viewport_size["width"], page.viewport_size["height"])


def test_the_controls_fade_and_come_back_when_the_pointer_moves(page: Page, library, serve):
    read(page, library, serve)
    showing(page)

    faded(page)
    page.mouse.move(400, 400)

    showing(page)


def test_turning_by_key_leaves_the_controls_away(page: Page, library, serve):
    read(page, library, serve)
    faded(page)

    page.keyboard.press("ArrowRight")

    shows(page, "Pages 6–7 of 12")
    expect(controls(page)).to_have_css("opacity", "0")


def test_on_the_ipad_a_tap_near_the_top_brings_the_controls_back_without_turning(ipad, library, serve):
    page = ipad(viewport=WIDE)
    open_at(page, library, serve, 4)
    enter_book_mode(page)
    faded(page)

    page.touchscreen.tap(WIDE["width"] * 0.75, 40)

    showing(page)
    page.wait_for_timeout(700)  # longer than a turn
    expect(spread(page)).to_have_accessible_name("Pages 4–5 of 12")

    page.touchscreen.tap(WIDE["width"] * 0.75, WIDE["height"] / 2)
    shows(page, "Pages 6–7 of 12")


def test_the_layout_choice_holds_after_a_reload(page: Page, library, serve):
    read(page, library, serve)
    shows(page, "Pages 4–5 of 12")
    expect(layout_button(page, "Auto")).to_have_attribute("aria-pressed", "true")

    layout_button(page, "One").click()
    shows(page, "Page 4 of 12")

    page.reload()
    enter_book_mode(page)

    shows(page, "Page 4 of 12")
    expect(layout_button(page, "One")).to_have_attribute("aria-pressed", "true")
    layout_button(page, "Two").click()
    shows(page, "Pages 4–5 of 12")


def test_after_choosing_a_layout_the_keys_still_turn(page: Page, library, serve):
    read(page, library, serve)

    layout_button(page, "Two").click()
    page.keyboard.press("Space")

    shows(page, "Pages 6–7 of 12")


def test_full_screen_on_and_off_keeps_the_spread(page: Page, library, serve):
    read(page, library, serve)
    before = spread(page).get_attribute("aria-label")

    full_screen_button(page).click()
    expect(full_screen_button(page)).to_have_attribute("aria-pressed", "true")
    assert page.evaluate("() => document.fullscreenElement !== null")
    shows(page, before)

    full_screen_button(page).click()
    expect(full_screen_button(page)).to_have_attribute("aria-pressed", "false")
    assert page.evaluate("() => document.fullscreenElement === null")
    shows(page, before)


def test_leaving_book_mode_leaves_full_screen(page: Page, library, serve):
    read(page, library, serve)
    full_screen_button(page).click()
    expect(full_screen_button(page)).to_have_attribute("aria-pressed", "true")

    book_mode_button(page).click()

    page.wait_for_function("() => document.fullscreenElement === null")
    expect(page.locator(".topbar")).to_have_css("opacity", "1")


@pytest.fixture
def sample(dictionary: SampleDictionary) -> SampleDictionary:
    dictionary.word("race", "noun", Sense("a contest of speed"))
    return dictionary


def test_a_typed_word_is_looked_up_and_typing_it_turns_no_pages(page: Page, library, serve, sample):
    read(page, library, serve, dictionary=sample.path)
    before = spread(page).get_attribute("aria-label")

    page.get_by_role("button", name="Dictionary", exact=True).click()
    box = dictionary_popover(page).get_by_role("searchbox", name="Look up a word")
    expect(box).to_be_focused()
    page.keyboard.type("a race")
    for key in ("ArrowLeft", "ArrowRight", "Home", "End"):
        page.keyboard.press(key)
    box.fill("race")
    page.keyboard.press("Enter")

    expect(dictionary_popover(page)).to_contain_text("a contest of speed")
    expect(spread(page)).to_have_accessible_name(before)

    page.keyboard.press("Escape")  # empties the search box, as in Document Mode
    page.keyboard.press("Escape")  # closes the Dictionary, not Book Mode
    expect(dictionary_popover(page)).to_be_hidden()
    expect(book_mode(page)).to_be_visible()
    page.mouse.move(400, 400)  # off the Dictionary button, where the mouse was
    faded(page)
    page.keyboard.press("Escape")
    expect(book_mode(page)).to_be_hidden()


def test_a_click_that_closes_the_dictionary_turns_no_page(page: Page, library, serve):
    read(page, library, serve)
    before = spread(page).get_attribute("aria-label")
    page.get_by_role("button", name="Dictionary", exact=True).click()

    page.mouse.click(page.viewport_size["width"] * 0.8, page.viewport_size["height"] * 0.7)

    expect(dictionary_popover(page)).to_be_hidden()
    page.wait_for_timeout(700)
    expect(spread(page)).to_have_accessible_name(before)


def test_the_controls_stay_while_the_dictionary_is_open(page: Page, library, serve):
    read(page, library, serve)
    page.get_by_role("button", name="Dictionary", exact=True).click()

    page.wait_for_timeout(4500)

    showing(page)


def test_the_bookmarks_panel_leaves_both_pages_in_view(page: Page, library, serve):
    read(page, library, serve)

    open_bookmarks_panel(page)

    shows(page, "Pages 4–5 of 12")
    panel = bookmarks_panel(page).bounding_box()
    layer = book_mode(page).bounding_box()
    assert layer["x"] + layer["width"] <= panel["x"] + 1


def test_closing_the_dictionary_by_clicking_into_a_note_leaves_the_typing_there(page: Page, library, serve):
    read(page, library, serve)
    before = spread(page).get_attribute("aria-label")
    open_bookmarks_panel(page)
    page.get_by_role("button", name="Bookmark this page").click()
    note = bookmarks_panel(page).get_by_role("textbox", name="Note")
    page.get_by_role("button", name="Dictionary", exact=True).click()
    expect(dictionary_popover(page)).to_be_visible()

    note.click()
    expect(dictionary_popover(page)).to_be_hidden()
    page.wait_for_timeout(200)  # the popover's toggle event comes after
    page.keyboard.type("a b")

    expect(note).to_have_value("a b")
    expect(spread(page)).to_have_accessible_name(before)


def test_using_a_control_by_touch_starts_the_wait_again(ipad, library, serve):
    page = ipad(viewport=WIDE)
    open_at(page, library, serve, 4)
    enter_book_mode(page)

    page.wait_for_timeout(2000)
    layout_button(page, "One").tap()
    page.wait_for_timeout(2000)  # past the first wait, within the second

    showing(page)


def test_the_controls_stay_under_a_mouse_that_rests_on_them(page: Page, library, serve):
    read(page, library, serve)
    layout_button(page, "Two").hover()

    page.wait_for_timeout(4500)

    showing(page)


def test_a_press_between_the_controls_turns_no_page(page: Page, library, serve):
    read(page, library, serve)
    before = spread(page).get_attribute("aria-label")
    one, two = layout_button(page, "One").bounding_box(), layout_button(page, "Two").bounding_box()

    page.mouse.click((one["x"] + one["width"] + two["x"]) / 2, one["y"] + one["height"] / 2)

    page.wait_for_timeout(700)
    expect(spread(page)).to_have_accessible_name(before)


def test_full_screen_lasts_across_book_mode_tabs_and_ends_on_the_shelf(page: Page, library, serve):
    library.pdf("Fiction/Emma.pdf", pages=5)
    read(page, library, serve)
    show_shelf(page)
    open_book(page, "Emma")
    enter_book_mode(page)
    full_screen_button(page).click()
    expect(full_screen_button(page)).to_have_attribute("aria-pressed", "true")

    page.mouse.move(400, 400)
    reader_tab(page, "Kim").click()
    expect(spread(page)).to_have_accessible_name("Pages 4–5 of 12")
    assert page.evaluate("() => document.fullscreenElement !== null")

    page.mouse.move(500, 400)
    page.get_by_role("tab", name="Shelf", exact=True).click()
    page.wait_for_function("() => document.fullscreenElement === null")
