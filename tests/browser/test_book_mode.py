"""Book Mode: the Spread over the viewer, and one Reading Position across both modes (ADR 0009)."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    active_viewer,
    bookmarks_panel,
    open_bookmarks_panel,
    select_in_viewer,
    book_mode,
    book_mode_button,
    book_titled,
    enter_book_mode,
    open_book,
    save_reading_position,
    shelf_card,
    spread,
    shows,
    viewer_eval,
)
from tests.browser.test_reading_position import PAGE_TOP_ON_SCREEN, record_saves, wait_for_save, wait_until_page_top_is

WIDE = {"width": 1400, "height": 900}
TALL = {"width": 700, "height": 1000}
PAGE_BORDER = 9  # px PDF.js draws round each page, above its content
# The dark ink on a canvas, cut to its bounding box and shrunk to a small grid, so that two
# drawings of a page compare whatever their size.
INK = """(canvas) => {
    const { width, height } = canvas;
    const data = canvas.getContext("2d").getImageData(0, 0, width, height).data;
    const box = [width, height, 0, 0];
    for (let y = 0; y < height; y++) {
        for (let x = 0; x < width; x++) {
            const at = (y * width + x) * 4;
            if (data[at + 3] < 250 || data[at] > 100) continue;
            // The layer around the pages is transparent in the canvas, so only ink counts.
            box[0] = Math.min(box[0], x); box[1] = Math.min(box[1], y);
            box[2] = Math.max(box[2], x + 1); box[3] = Math.max(box[3], y + 1);
        }
    }
    const grid = canvas.ownerDocument.createElement("canvas");
    grid.width = 160; grid.height = 12;
    const context = grid.getContext("2d");
    context.drawImage(canvas, box[0], box[1], box[2] - box[0], box[3] - box[1], 0, 0, 160, 12);
    const small = context.getImageData(0, 0, 160, 12).data;
    return { shape: (box[2] - box[0]) / (box[3] - box[1]), ink: Array.from({ length: 160 * 12 }, (_, i) => small[i * 4]) };
}"""


def open_at(page: Page, library, serve, number: int, pages: int = 12, ratio: float = 0.0, viewport: dict = WIDE) -> str:
    library.pdf("Fiction/Kim.pdf", pages=pages, text="Kim")
    base_url = serve()
    page.set_viewport_size(viewport)
    save_reading_position(page, base_url, book_titled(page, base_url, "Kim"), number, ratio)
    page.goto(base_url)
    open_book(page, "Kim")
    wait_for_page(page, number, ratio)
    return base_url


def wait_for_page(page: Page, number: int, ratio: float = 0.0) -> None:
    expect(active_viewer(page).locator("#pageNumber")).to_have_value(str(number))
    if ratio:
        page.wait_for_timeout(300)  # the offset is restored just after the page


def scale_value(page: Page) -> str:
    return viewer_eval(page, "() => PDFViewerApplication.pdfViewer.currentScaleValue")


def saved_position(page: Page, base_url: str) -> dict:
    book = book_titled(page, base_url, "Kim")
    return page.request.get(f"{base_url}{book['position_url']}").json()["position"]


def test_entering_and_leaving_without_turning_moves_nothing(page: Page, library, serve):
    open_at(page, library, serve, 5, ratio=0.4)
    top, zoom = viewer_eval(page, PAGE_TOP_ON_SCREEN, 5), scale_value(page)
    saves = record_saves(page)

    enter_book_mode(page)
    shows(page, "Pages 4–5 of 12")
    page.keyboard.press("Escape")

    expect(book_mode(page)).to_be_hidden()
    page.wait_for_timeout(500)
    assert viewer_eval(page, PAGE_TOP_ON_SCREEN, 5) == top
    assert scale_value(page) == zoom
    assert saves == []


def test_the_cover_stands_alone_and_then_pages_pair(page: Page, library, serve):
    open_at(page, library, serve, 1, pages=6)
    enter_book_mode(page)
    shows(page, "Page 1 of 6")
    for key, pages in [
        ("ArrowRight", "Pages 2–3 of 6"),
        ("PageDown", "Pages 4–5 of 6"),
        ("Space", "Page 6 of 6"),
        ("ArrowRight", "Page 6 of 6"),
        ("Shift+Space", "Pages 4–5 of 6"),
        ("PageUp", "Pages 2–3 of 6"),
        ("ArrowLeft", "Page 1 of 6"),
        ("ArrowLeft", "Page 1 of 6"),
        ("End", "Page 6 of 6"),
        ("Home", "Page 1 of 6"),
    ]:
        page.keyboard.press(key)
        shows(page, pages)


def test_a_click_on_the_right_goes_on_and_on_the_left_goes_back(page: Page, library, serve):
    open_at(page, library, serve, 1, pages=6)
    enter_book_mode(page)
    box = book_mode(page).bounding_box()
    page.mouse.click(box["x"] + box["width"] * 0.8, box["y"] + box["height"] / 2)
    shows(page, "Pages 2–3 of 6")
    page.mouse.click(box["x"] + box["width"] * 0.2, box["y"] + box["height"] / 2)
    shows(page, "Page 1 of 6")


def test_the_reading_position_follows_the_turns(page: Page, library, serve):
    base_url = open_at(page, library, serve, 1)
    enter_book_mode(page)
    for _ in range(3):
        page.keyboard.press("ArrowRight")
    shows(page, "Pages 6–7 of 12")

    book_mode_button(page).click()

    wait_until_page_top_is(page, 6, -PAGE_BORDER)
    page.wait_for_timeout(2500)
    assert saved_position(page, base_url)["locator"]["value"] == 6
    page.reload()
    wait_for_page(page, 6)


def test_a_tall_window_shows_one_page_and_a_resize_keeps_the_place(page: Page, library, serve):
    open_at(page, library, serve, 5, viewport=TALL)
    enter_book_mode(page)
    shows(page, "Page 5 of 12")
    page.set_viewport_size(WIDE)
    shows(page, "Pages 4–5 of 12")
    page.set_viewport_size(TALL)
    shows(page, "Page 5 of 12")


def test_the_last_pages_are_saved_though_a_small_zoom_cant_scroll_to_them(page: Page, library, serve):
    base_url = open_at(page, library, serve, 1)
    viewer_eval(page, "() => { PDFViewerApplication.pdfViewer.currentScaleValue = '0.25'; }")
    enter_book_mode(page)
    saves = record_saves(page)

    page.keyboard.press("End")

    shows(page, "Page 12 of 12")
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 12)
    book_mode_button(page).click()
    page.wait_for_timeout(2500)
    assert saved_position(page, base_url)["locator"]["value"] == 12


def test_each_reader_tab_has_its_own_mode_and_an_unreadable_book_has_none(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=8, text="Kim")
    library.pdf("Fiction/Emma.pdf", pages=8, text="Emma")
    library.truncated_pdf("Fiction/Torn.pdf")
    page.set_viewport_size(WIDE)
    page.goto(serve())
    open_book(page, "Kim")
    enter_book_mode(page)
    page.keyboard.press("ArrowRight")
    shows(page, "Pages 2–3 of 8")

    open_book(page, "Emma")
    expect(book_mode(page)).to_be_hidden()
    expect(book_mode_button(page)).to_have_attribute("aria-pressed", "false")
    page.get_by_role("tab", name="Kim", exact=True).click()
    shows(page, "Pages 2–3 of 8")
    expect(book_mode_button(page)).to_have_attribute("aria-pressed", "true")

    page.get_by_role("tab", name="Shelf", exact=True).click()
    shelf_card(page, "Torn").click()
    expect(book_mode_button(page)).to_be_hidden()
    expect(book_mode(page)).to_be_hidden()


def test_a_books_own_fonts_are_drawn_as_in_document_mode(page: Page, library, serve):
    library.pdf_with_own_font("Fiction/Kim.pdf", "Sphinx of black quartz, judge my vow")
    page.set_viewport_size(TALL)
    page.goto(serve())
    viewer = open_book(page, "Kim")
    drawn = viewer.locator('.page[data-page-number="1"][data-loaded="true"] canvas')
    expect(drawn).to_be_visible()
    in_document_mode = drawn.evaluate(INK)

    enter_book_mode(page)
    shows(page, "Page 1 of 1")

    in_book_mode = spread(page).evaluate(INK)
    assert abs(in_book_mode["shape"] / in_document_mode["shape"] - 1) < 0.05
    pairs = zip(in_book_mode["ink"], in_document_mode["ink"])
    assert sum(abs(a - b) for a, b in pairs) / len(in_book_mode["ink"]) < 25


def test_after_a_catch_up_leaving_stays_where_the_other_device_was(page: Page, library, serve):
    base_url = open_at(page, library, serve, 1)
    enter_book_mode(page)
    page.keyboard.press("ArrowRight")
    shows(page, "Pages 2–3 of 12")
    page.wait_for_timeout(2500)
    save_reading_position(page, base_url, book_titled(page, base_url, "Kim"), 9, sequence=2)

    page.evaluate("() => window.dispatchEvent(new Event('focus'))")
    shows(page, "Pages 8–9 of 12")
    page.keyboard.press("Escape")

    wait_for_page(page, 9)
    page.wait_for_timeout(2500)
    assert saved_position(page, base_url)["locator"]["value"] == 9


def test_a_bookmark_in_book_mode_ignores_a_selection_made_before(page: Page, library, serve):
    open_at(page, library, serve, 1)
    open_bookmarks_panel(page)
    select_in_viewer(page, "Kim")
    enter_book_mode(page)
    page.keyboard.press("End")
    shows(page, "Page 12 of 12")

    page.get_by_role("button", name="Bookmark this page").click()

    expect(bookmarks_panel(page).get_by_label("Note")).to_have_value("")
    expect(bookmarks_panel(page).get_by_label("Label")).to_have_value("Page 12")


def test_a_rebuilt_tab_shows_the_page_saved_though_the_viewer_cant_scroll_to_it(page: Page, library, serve):
    open_at(page, library, serve, 1)
    viewer_eval(page, "() => { PDFViewerApplication.pdfViewer.currentScaleValue = '0.25'; }")
    enter_book_mode(page)
    page.keyboard.press("End")
    shows(page, "Page 12 of 12")
    page.wait_for_timeout(2500)

    page.reload()
    expect(active_viewer(page).locator('.page[data-page-number="1"]')).to_be_attached()
    enter_book_mode(page)

    shows(page, "Page 12 of 12")


def test_escape_in_the_bookmark_form_stays_in_book_mode(page: Page, library, serve):
    open_at(page, library, serve, 4)
    enter_book_mode(page)
    open_bookmarks_panel(page)
    page.get_by_role("button", name="Bookmark this page").click()
    expect(bookmarks_panel(page).get_by_label("Label")).to_be_focused()

    page.keyboard.press("Escape")

    page.wait_for_timeout(300)
    expect(book_mode(page)).to_be_visible()


def test_book_modes_styles_leave_the_shelf_cards_alone(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3, text="Kim")
    page.goto(serve())

    pages = shelf_card(page, "Kim").get_by_text("3 pages")

    assert pages.bounding_box()["height"] < 30
