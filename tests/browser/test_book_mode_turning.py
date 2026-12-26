"""Book Mode's page turns: the curl, taking hold of a page, and doing without the animation."""

import pytest
from playwright.sync_api import Page, expect

from tests.browser.reader_ui import PORTRAIT, book_mode, enter_book_mode, shows
from tests.browser.test_book_mode import TALL, WIDE, open_at, saved_position
from tests.browser.test_reading_position import record_saves

# Notes every time the curl's layer comes into view.
WATCH_THE_CURL = """() => {
    window.curls = 0;
    const layer = document.querySelector(".book-curl");
    if (layer) new MutationObserver(() => { if (!layer.hidden) window.curls += 1; })
        .observe(layer, { attributes: true, attributeFilter: ["hidden"] });
}"""


def curl(page: Page):
    return page.locator(".book-curl")


def drag(page: Page, from_x: float, by_x: float, release_after_ms: int = 250) -> None:
    """Drag across Book Mode, from `from_x` (of its width) by `by_x` page-widths-ish of it,
    and hold still before letting go, so it isn't a flick."""
    box = book_mode(page).bounding_box()
    x, y = box["x"] + box["width"] * from_x, box["y"] + box["height"] * 0.8
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + box["width"] * by_x, y - box["height"] * 0.1, steps=8)
    page.wait_for_timeout(release_after_ms)
    page.mouse.up()


def flick(page: Page, from_x: float, by_x: float) -> None:
    """A short, fast drag let go on the move. The events carry their own times, so the
    speed doesn't depend on how fast this browser draws."""
    box = book_mode(page).bounding_box()
    y = box["y"] + box["height"] * 0.8
    cdp = page.context.new_cdp_session(page)
    start = page.evaluate("() => Date.now() / 1000")

    def send(kind: str, x: float, ms: int) -> None:
        cdp.send(
            "Input.dispatchMouseEvent",
            {"type": kind, "x": x, "y": y, "button": "left", "buttons": 1, "clickCount": 1, "timestamp": start + ms / 1000},
        )

    x = box["x"] + box["width"] * from_x
    send("mousePressed", x, 0)
    for step in range(1, 5):
        send("mouseMoved", x + box["width"] * by_x * step / 4, step * 16)
    send("mouseReleased", x + box["width"] * by_x, 70)


def test_a_key_and_a_click_turn_with_the_curl(page: Page, library, serve):
    open_at(page, library, serve, 1, viewport=WIDE)
    enter_book_mode(page)
    expect(curl(page)).to_be_hidden()

    page.keyboard.press("ArrowRight")
    expect(curl(page)).to_be_visible()
    shows(page, "Pages 2–3 of 12")
    expect(curl(page)).to_be_hidden()

    box = book_mode(page).bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.2, box["y"] + box["height"] / 2)
    expect(curl(page)).to_be_visible()
    shows(page, "Page 1 of 12")
    expect(curl(page)).to_be_hidden()


def test_a_drag_past_half_way_turns_and_is_saved(page: Page, library, serve):
    base_url = open_at(page, library, serve, 4)
    enter_book_mode(page)

    drag(page, 0.75, -0.4)

    shows(page, "Pages 6–7 of 12")
    page.wait_for_timeout(2500)
    assert saved_position(page, base_url)["locator"]["value"] == 6

    drag(page, 0.25, 0.4)
    shows(page, "Pages 4–5 of 12")


def test_a_short_drag_falls_back_and_saves_nothing(page: Page, library, serve):
    open_at(page, library, serve, 4)
    enter_book_mode(page)
    saves = record_saves(page)

    drag(page, 0.75, -0.08)

    expect(curl(page)).to_be_hidden()
    shows(page, "Pages 4–5 of 12")
    page.wait_for_timeout(500)
    assert saves == []


def test_a_quick_flick_turns_however_short(page: Page, library, serve):
    open_at(page, library, serve, 4)
    enter_book_mode(page)

    flick(page, 0.75, -0.12)

    shows(page, "Pages 6–7 of 12")


def test_one_page_turns_both_ways_by_dragging(page: Page, library, serve):
    open_at(page, library, serve, 4, viewport=TALL)
    enter_book_mode(page)
    drag(page, 0.85, -0.6)
    shows(page, "Page 5 of 12")
    drag(page, 0.15, 0.6)
    shows(page, "Page 4 of 12")


def test_many_quick_presses_end_on_the_right_spread(page: Page, library, serve):
    base_url = open_at(page, library, serve, 1, pages=30)
    enter_book_mode(page)

    for _ in range(9):
        page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowLeft")

    shows(page, "Pages 16–17 of 30")
    expect(curl(page)).to_be_hidden()
    page.wait_for_timeout(2500)
    assert saved_position(page, base_url)["locator"]["value"] == 16


def test_leaving_in_mid_turn_keeps_the_page_being_turned_to(page: Page, library, serve):
    base_url = open_at(page, library, serve, 1)
    enter_book_mode(page)
    page.keyboard.press("ArrowRight")
    page.keyboard.press("Escape")

    page.wait_for_timeout(2500)
    assert saved_position(page, base_url)["locator"]["value"] == 2


def test_with_reduced_motion_pages_change_at_once(page: Page, library, serve):
    page.emulate_media(reduced_motion="reduce")
    open_at(page, library, serve, 1)
    enter_book_mode(page)
    page.evaluate(WATCH_THE_CURL)

    page.keyboard.press("ArrowRight")

    shows(page, "Pages 2–3 of 12")
    assert page.evaluate("() => window.curls") == 0


def test_without_webgl_book_mode_still_turns_pages(page: Page, library, serve):
    page.add_init_script(
        """const get = HTMLCanvasElement.prototype.getContext;
        HTMLCanvasElement.prototype.getContext = function (kind, ...rest) {
            return kind.startsWith("webgl") ? null : get.call(this, kind, ...rest);
        };"""
    )
    open_at(page, library, serve, 1)
    enter_book_mode(page)

    page.keyboard.press("ArrowRight")
    shows(page, "Pages 2–3 of 12")
    drag(page, 0.75, -0.4)
    shows(page, "Pages 4–5 of 12")


@pytest.mark.parametrize(
    "viewport, right, pages",
    [(WIDE, "800px", "Page 6 of 12"), (TALL, "-700px", "Pages 4–5 of 12")],
    ids=["two-to-one", "one-to-two"],
)
def test_a_resize_in_mid_turn_lands_where_the_turn_was_going(page: Page, library, serve, viewport, right, pages):
    open_at(page, library, serve, 4, viewport=viewport)
    enter_book_mode(page)

    # In one task, so the leaf is certainly still in the air when the room changes.
    page.evaluate(
        """(right) => {
            window.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight" }));
            document.getElementById("book-mode").style.right = right;
        }""",
        right,
    )

    shows(page, pages)


def test_a_quick_second_turn_curls_too(page: Page, library, serve):
    open_at(page, library, serve, 1, viewport=WIDE)
    enter_book_mode(page)

    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(100)
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(150)

    expect(curl(page)).to_be_visible(timeout=1)  # still in the air, not snapped into place
    shows(page, "Pages 4–5 of 12")


def test_a_tap_that_drifts_a_little_still_turns(ipad, library, serve):
    page = ipad()
    open_at(page, library, serve, 4, viewport=PORTRAIT)
    enter_book_mode(page)
    box = book_mode(page).bounding_box()
    x, y = box["x"] + box["width"] * 0.8, box["y"] + box["height"] / 2
    cdp = page.context.new_cdp_session(page)

    for kind, at in [("touchStart", x), ("touchMove", x - 10), ("touchEnd", None)]:
        points = [] if at is None else [{"x": at, "y": y}]
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})

    shows(page, "Page 5 of 12")
