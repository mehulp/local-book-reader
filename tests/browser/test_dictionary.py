"""The Dictionary in a Reader Tab (#50): a popover under the top bar's "Dictionary" button,
where a typed word shows its definitions and synonyms, and a synonym looks itself up."""

import pytest
from playwright.sync_api import Page, expect

from tests.browser.reader_ui import active_viewer, dictionary_popover, open_book, reader_tab, show_shelf
from tests.browser.test_library_drive import come_back_to_the_window, missing_drive
from tests.dictionary import SampleDictionary, Sense


@pytest.fixture
def sample(dictionary: SampleDictionary) -> SampleDictionary:
    dictionary.word(
        "run",
        "verb",
        Sense("move fast on foot", examples=["Don't run in the corridor"], synonyms=["race"]),
        Sense("be in charge of", synonyms=["operate"]),
    )
    dictionary.word("race", "noun", Sense("a contest of speed"))
    return dictionary


def dictionary_button(page: Page):
    return page.get_by_role("button", name="Dictionary", exact=True)


def search_box(page: Page):
    return dictionary_popover(page).get_by_role("searchbox", name="Look up a word")


def open_dictionary(page: Page) -> None:
    dictionary_button(page).click()
    expect(dictionary_popover(page)).to_be_visible()


def look_up(page: Page, word: str) -> None:
    search_box(page).fill(word)
    search_box(page).press("Enter")


def test_the_button_opens_an_empty_search_ready_to_type_in(page: Page, library, serve, sample):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve(dictionary=sample.path))
    expect(dictionary_button(page)).to_be_hidden()  # on the Shelf: no Book to read
    open_book(page, "Kim")

    open_dictionary(page)

    expect(search_box(page)).to_be_focused()
    expect(search_box(page)).to_have_value("")
    expect(dictionary_popover(page)).to_contain_text("Definitions from Open English WordNet (CC BY 4.0).")
    button, box = dictionary_button(page).bounding_box(), dictionary_popover(page).bounding_box()
    assert box["y"] >= button["y"] + button["height"]  # under the button
    assert abs((box["x"] + box["width"]) - (button["x"] + button["width"])) <= 1  # their right edges in line
    assert box["width"] <= 360


def test_what_is_typed_as_it_opens_is_kept(page: Page, library, serve, sample):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")

    typed = page.evaluate(
        """async () => {
            document.getElementById("dictionary-toggle").click();
            document.getElementById("dictionary-word").value = "run";  // before the popover's events have run
            await new Promise((resolve) => setTimeout(resolve, 100));
            return document.getElementById("dictionary-word").value;
        }"""
    )

    assert typed == "run"


def test_a_typed_word_shows_its_senses_and_a_synonym_looks_itself_up(page: Page, library, serve, sample):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    open_dictionary(page)

    look_up(page, "Running")

    entry = dictionary_popover(page).locator(".dictionary-entry")
    expect(entry).to_have_count(1)
    expect(entry.get_by_role("heading")).to_have_text("run verb")
    expect(entry.get_by_role("listitem")).to_have_text(
        [
            "move fast on foot“Don't run in the corridor”Synonyms: race",
            "be in charge ofSynonyms: operate",
        ]
    )

    entry.get_by_role("button", name="race").click()

    expect(search_box(page)).to_have_value("race")
    expect(dictionary_popover(page).locator(".dictionary-entry").get_by_role("heading")).to_have_text(["race noun", "race verb"])
    expect(dictionary_popover(page)).to_contain_text("a contest of speed")


def test_a_word_it_doesnt_have_is_not_found(page: Page, library, serve, sample):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    open_dictionary(page)

    look_up(page, "xyzzy")

    expect(dictionary_popover(page)).to_contain_text("No entry for “xyzzy”.")


def test_without_a_dictionary_it_says_how_to_get_one(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve())  # no Dictionary
    open_book(page, "Kim")
    open_dictionary(page)

    look_up(page, "run")

    expect(dictionary_popover(page)).to_contain_text("The Dictionary isn't installed. Deploy again to add it.")
    page.keyboard.press("Escape")
    expect(active_viewer(page).locator('.page[data-page-number="1"]')).to_be_attached()  # nothing else broke


def test_esc_a_click_outside_a_click_in_the_viewer_and_a_tab_switch_close_it(page: Page, library, serve, sample):
    library.pdf("Fiction/Kim.pdf", pages=3)
    library.pdf("Fiction/Amy.pdf", pages=3)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Amy")
    open_book(page, "Kim")

    open_dictionary(page)
    page.keyboard.press("Escape")
    expect(dictionary_popover(page)).to_be_hidden()

    open_dictionary(page)
    tabs = page.get_by_role("tablist", name="Reader Tabs")
    tabs.click(position={"x": tabs.bounding_box()["width"] - 5, "y": 5})  # the strip's empty end
    expect(dictionary_popover(page)).to_be_hidden()

    open_dictionary(page)
    active_viewer(page).locator('.page[data-page-number="1"]').click()
    expect(dictionary_popover(page)).to_be_hidden()

    open_dictionary(page)
    reader_tab(page, "Amy").click()
    expect(dictionary_popover(page)).to_be_hidden()

    show_shelf(page)
    expect(dictionary_button(page)).to_be_hidden()


def test_it_opens_empty_again_and_the_button_closes_it_too(page: Page, library, serve, sample):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")
    open_dictionary(page)
    look_up(page, "run")
    expect(dictionary_popover(page).locator(".dictionary-entry")).to_have_count(1)

    dictionary_button(page).click()
    expect(dictionary_popover(page)).to_be_hidden()
    open_dictionary(page)

    expect(search_box(page)).to_have_value("")
    expect(dictionary_popover(page).locator(".dictionary-entry")).to_have_count(0)


def test_a_book_that_cant_be_opened_still_offers_the_dictionary(page: Page, library, serve, sample):
    library.pdf("Fiction/Locked.pdf", password="secret")
    page.goto(serve(dictionary=sample.path))
    show_shelf(page)
    page.locator("#books .book").first.click()
    expect(page.get_by_role("alert").filter(has_text="This Book can't be opened")).to_be_visible()

    open_dictionary(page)
    look_up(page, "run")

    expect(dictionary_popover(page)).to_contain_text("move fast on foot")


def test_with_the_library_drive_unplugged_it_still_looks_words_up(page: Page, library, serve, sample, tmp_path):
    library.pdf("Fiction/Kim.pdf", pages=3)
    page.goto(serve(dictionary=sample.path))
    open_book(page, "Kim")

    library.root.rename(tmp_path / "unplugged")
    come_back_to_the_window(page)
    expect(missing_drive(page)).to_be_visible()

    open_dictionary(page)
    look_up(page, "run")

    expect(dictionary_popover(page)).to_contain_text("move fast on foot")
