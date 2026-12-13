"""A word chosen in the viewer opens the Dictionary beside it (#51): double-clicked with a
mouse, or selected and left a moment by touch. More than one word is left alone, for
quoting; so is anything selected in our own page."""

import pytest
from playwright.sync_api import Page, expect

from tests.browser.reader_ui import ACTIVE_VIEWER, active_viewer, bookmarks_panel, open_book, open_bookmarks_panel
from tests.browser.test_reading_position import viewer_eval
from tests.browser.test_touch_layout import PORTRAIT, ipad  # noqa: F401
from tests.dictionary import SampleDictionary, Sense

TEXT = "The lama ran away"  # on each page, before " - page N"
SETTLED = 1000  # ms: longer than a touch selection takes to settle


@pytest.fixture
def sample(dictionary: SampleDictionary) -> SampleDictionary:
    dictionary.word("lama", "noun", Sense("a Buddhist monk of Tibet or Mongolia"))
    dictionary.word("run", "verb", Sense("move fast on foot"))
    dictionary.irregular("ran", "verb", "run")
    return dictionary


@pytest.fixture
def kim(library):
    library.pdf("Fiction/Kim.pdf", pages=3, text=TEXT)


def popover(page: Page):
    return page.get_by_role("dialog", name="Dictionary")


def words_at(page: Page, words: str, number: int = 1) -> dict:
    """Where the words are on page `number` of the active viewer, in our page's coordinates."""
    expect(active_viewer(page).locator(f'.page[data-page-number="{number}"] .textLayer span', has_text=words)).to_be_attached()
    box = viewer_eval(
        page,
        """([words, number]) => {
            for (const span of document.querySelectorAll(`.page[data-page-number="${number}"] .textLayer span`)) {
                const text = span.firstChild;
                const at = text?.data?.indexOf(words) ?? -1;
                if (at < 0) continue;
                const range = document.createRange();
                range.setStart(text, at);
                range.setEnd(text, at + words.length);
                const r = range.getBoundingClientRect();
                return { x: r.left, y: r.top, width: r.width, height: r.height };
            }
            return null;
        }""",
        words,
        number,
    )
    frame = page.locator(ACTIVE_VIEWER).bounding_box()
    return {**box, "x": box["x"] + frame["x"], "y": box["y"] + frame["y"]}


def select_in_viewer(page: Page, words: str) -> None:
    """Select the words in the viewer's text layer, as a long press and drag by touch would."""
    viewer_eval(
        page,
        """([words]) => {
            for (const span of document.querySelectorAll(".textLayer span")) {
                const text = span.firstChild;
                const at = text?.data?.indexOf(words) ?? -1;
                if (at < 0) continue;
                const range = document.createRange();
                range.setStart(text, at);
                range.setEnd(text, at + words.length);
                getSelection().removeAllRanges();
                getSelection().addRange(range);
                return;
            }
            throw new Error(`no ${words} in the text layer`);
        }""",
        words,
    )


def double_click(page: Page, word: str, number: int = 1) -> dict:
    box = words_at(page, word, number)
    page.mouse.dblclick(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    return box


def overlaps(a: dict, b: dict) -> bool:
    return a["x"] < b["x"] + b["width"] and b["x"] < a["x"] + a["width"] and a["y"] < b["y"] + b["height"] and b["y"] < a["y"] + a["height"]


def test_a_double_clicked_word_is_looked_up_beside_it(page: Page, kim, serve, sample):
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")

    word = double_click(page, "lama")

    expect(popover(page)).to_be_visible()
    expect(popover(page)).to_contain_text("a Buddhist monk of Tibet or Mongolia")
    expect(popover(page).get_by_role("searchbox")).to_have_value("lama")
    box = popover(page).bounding_box()
    assert not overlaps(box, word), (box, word)
    assert box["y"] >= word["y"] + word["height"]  # below it: there's room
    assert box["y"] + box["height"] <= page.viewport_size["height"]


def test_an_inflected_word_finds_its_base_form(page: Page, kim, serve, sample):
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")

    double_click(page, "ran")

    expect(popover(page)).to_contain_text("move fast on foot")


def test_with_no_room_below_the_word_it_opens_above(page: Page, kim, serve, sample):
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    words_at(page, "lama", 2)
    viewer_eval(  # page 2's line of text near the window's foot
        page,
        """() => {
            const container = document.getElementById("viewerContainer");
            const line = document.querySelector('.page[data-page-number="2"] .textLayer span').getBoundingClientRect();
            container.scrollTop += line.bottom - (container.getBoundingClientRect().bottom - 40);
        }""",
    )
    page.wait_for_timeout(300)  # the scroll has settled, and with it the page number

    word = double_click(page, "lama", 2)

    expect(popover(page)).to_contain_text("a Buddhist monk")
    box = popover(page).bounding_box()
    assert box["y"] + box["height"] <= word["y"], (box, word)  # above it
    assert box["y"] >= 0


def test_a_selection_of_two_words_opens_nothing(page: Page, kim, serve, sample):
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    start, end = words_at(page, "lama"), words_at(page, "ran")

    page.mouse.move(start["x"] + 1, start["y"] + start["height"] / 2)  # dragged across, as to quote
    page.mouse.down()
    page.mouse.move(end["x"] + end["width"] - 1, end["y"] + end["height"] / 2, steps=5)
    page.mouse.up()
    page.wait_for_timeout(SETTLED)

    assert "lama ran" in viewer_eval(page, "() => getSelection().toString()")
    expect(popover(page)).to_be_hidden()


def test_esc_or_turning_the_page_closes_it(page: Page, kim, serve, sample):
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")

    double_click(page, "lama")
    expect(popover(page)).to_be_visible()
    page.keyboard.press("Escape")
    expect(popover(page)).to_be_hidden()

    double_click(page, "lama")
    expect(popover(page)).to_be_visible()
    viewer_eval(page, "() => { PDFViewerApplication.page = 3; }")
    expect(popover(page)).to_be_hidden()


def test_the_button_still_opens_it_under_itself_after_a_word(page: Page, kim, serve, sample):
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    double_click(page, "lama")
    expect(popover(page)).to_be_visible()
    page.keyboard.press("Escape")

    page.get_by_role("button", name="Dictionary", exact=True).click()

    button, box = page.get_by_role("button", name="Dictionary", exact=True).bounding_box(), popover(page).bounding_box()
    assert abs((box["x"] + box["width"]) - (button["x"] + button["width"])) <= 1
    expect(popover(page).get_by_role("searchbox")).to_be_focused()
    expect(popover(page).get_by_role("searchbox")).to_have_value("")


def test_by_touch_a_word_selected_and_left_is_looked_up_below_it(ipad, kim, serve, sample):
    page = ipad(PORTRAIT)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    word = words_at(page, "lama")

    select_in_viewer(page, "lama")

    expect(popover(page)).to_contain_text("a Buddhist monk of Tibet or Mongolia")
    box = popover(page).bounding_box()
    assert box["y"] >= word["y"] + word["height"], (box, word)  # below, clear of iPadOS's own menu above
    expect(popover(page).get_by_role("searchbox")).not_to_be_focused()  # no keyboard popping up


def test_by_touch_two_words_selected_open_nothing(ipad, kim, serve, sample):
    page = ipad(PORTRAIT)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")

    select_in_viewer(page, "lama ran")
    page.wait_for_timeout(SETTLED)

    expect(popover(page)).to_be_hidden()


def test_text_chosen_in_a_bookmarks_note_opens_nothing(page: Page, kim, serve, sample):
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    bookmarks_panel(page).get_by_role("button", name="Bookmark this page").click()
    note = bookmarks_panel(page).get_by_role("textbox", name="Note")
    note.fill("lama")

    note.dblclick()
    page.wait_for_timeout(SETTLED)

    expect(popover(page)).to_be_hidden()


def test_by_touch_text_selected_in_a_bookmarks_note_opens_nothing(ipad, kim, serve, sample):
    page = ipad(PORTRAIT)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    open_bookmarks_panel(page)
    bookmarks_panel(page).get_by_role("button", name="Bookmark this page").tap()
    note = bookmarks_panel(page).get_by_role("textbox", name="Note")
    note.fill("lama")

    note.evaluate("note => note.setSelectionRange(0, 4)")
    page.wait_for_timeout(SETTLED)

    expect(popover(page)).to_be_hidden()
