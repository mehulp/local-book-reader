"""Book Mode's page sound: timed to the landing, silent when nothing turns, and remembered."""

import pytest
from playwright.sync_api import Page, expect

from tests.browser.reader_ui import book_mode, enter_book_mode, shows
from tests.browser.test_book_mode import open_at
from tests.browser.test_book_mode_turning import drag

SNAP = 0.45  # s into the clip that the page is heard to land, measured in the recording

# Notes each sound the page starts: its length, how long from now it starts, how far in,
# and how fast it plays.
SPY = """window.sounds = [];
const start = AudioBufferSourceNode.prototype.start;
AudioBufferSourceNode.prototype.start = function (when = 0, offset = 0) {
    window.sounds.push({
        length: this.buffer.duration,
        delay: Math.max(when - this.context.currentTime, 0),
        offset,
        rate: this.playbackRate.value,
    });
    return start.call(this, when, offset);
};"""


def sounds(page: Page) -> list[dict]:
    return page.evaluate("() => window.sounds")


def sound_button(page: Page):
    return book_mode(page).get_by_role("button", name="Page sound")


def start_reading(page: Page, library, serve) -> None:
    page.add_init_script(SPY)
    open_at(page, library, serve, 4)
    enter_book_mode(page)
    # The clip is fetched and decoded after the gesture that lets audio start.
    expect(book_mode(page)).to_have_attribute("data-sound", "ready")


def landing_after(sound: dict) -> float:
    """Seconds from the start of the turn until the clip's snap is heard."""
    return sound["delay"] + (SNAP - sound["offset"]) / sound["rate"]


def test_a_turn_plays_the_page_sound_timed_to_its_landing(page: Page, library, serve):
    start_reading(page, library, serve)

    page.keyboard.press("ArrowRight")
    shows(page, "Pages 6–7 of 12")

    (sound,) = sounds(page)
    assert sound["length"] == pytest.approx(1.11, abs=0.02)
    assert landing_after(sound) == pytest.approx(0.5, abs=0.06)


def test_the_rest_of_a_dragged_turn_starts_part_way_into_the_sound(page: Page, library, serve):
    start_reading(page, library, serve)

    drag(page, 0.75, -0.55)  # most of the way over

    shows(page, "Pages 6–7 of 12")
    (sound,) = sounds(page)
    assert sound["offset"] > 0.1
    assert landing_after(sound) < 0.35


def test_a_page_that_falls_back_is_silent(page: Page, library, serve):
    start_reading(page, library, serve)

    drag(page, 0.75, -0.08)

    page.wait_for_timeout(700)
    assert sounds(page) == []


def test_a_change_without_animation_is_silent(page: Page, library, serve):
    start_reading(page, library, serve)

    page.keyboard.press("End")

    shows(page, "Page 12 of 12")
    assert sounds(page) == []


def test_sound_turned_off_stays_off_after_a_reload(page: Page, library, serve):
    start_reading(page, library, serve)
    expect(sound_button(page)).to_have_attribute("aria-pressed", "true")

    sound_button(page).click()

    expect(sound_button(page)).to_have_attribute("aria-pressed", "false")
    shows(page, "Pages 4–5 of 12")  # the button's click turned no page
    page.keyboard.press("ArrowRight")
    shows(page, "Pages 6–7 of 12")
    assert sounds(page) == []

    page.wait_for_timeout(2500)
    page.reload()
    expect(page.locator("iframe.viewer")).to_be_attached()
    enter_book_mode(page)
    expect(sound_button(page)).to_have_attribute("aria-pressed", "false")
    page.keyboard.press("ArrowRight")
    shows(page, "Pages 8–9 of 12")
    assert sounds(page) == []


# Notes each time a sound is told to fade.
WATCH_FADES = """() => {
    window.fades = 0;
    const fade = AudioParam.prototype.setTargetAtTime;
    AudioParam.prototype.setTargetAtTime = function (target, ...rest) {
        if (target === 0) window.fades += 1;
        return fade.call(this, target, ...rest);
    };
}"""


def test_the_sound_fades_when_the_next_page_is_taken_hold_of(page: Page, library, serve):
    start_reading(page, library, serve)
    page.keyboard.press("ArrowRight")
    shows(page, "Pages 6–7 of 12")
    page.evaluate(WATCH_FADES)

    drag(page, 0.75, -0.08)  # held, then falls back

    assert page.evaluate("() => window.fades") >= 1
    assert len(sounds(page)) == 1


@pytest.mark.parametrize("key", ["Escape", "End"], ids=["leaving", "a-jump"])
def test_the_sound_fades_on_leaving_and_on_a_jump(page: Page, library, serve, key):
    start_reading(page, library, serve)
    page.keyboard.press("ArrowRight")
    shows(page, "Pages 6–7 of 12")
    page.evaluate(WATCH_FADES)

    page.keyboard.press(key)

    page.wait_for_function("() => window.fades >= 1")


def test_after_using_the_sound_button_space_still_turns_the_page(page: Page, library, serve):
    start_reading(page, library, serve)
    sound_button(page).click()

    page.keyboard.press("Space")

    shows(page, "Pages 6–7 of 12")
    expect(sound_button(page)).to_have_attribute("aria-pressed", "false")


def test_a_clip_that_failed_to_load_is_fetched_again(page: Page, library, serve):
    failed = []

    def fail_once(route):
        if failed:
            return route.fallback()
        failed.append(route)
        route.abort()

    page.route("**/sounds/page-turn.wav", fail_once)
    open_at(page, library, serve, 4)
    enter_book_mode(page)
    page.wait_for_timeout(300)

    page.keyboard.press("ArrowRight")  # a gesture: try again

    expect(book_mode(page)).to_have_attribute("data-sound", "ready")
