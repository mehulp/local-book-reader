"""Every Book reopens at its exact Reading Position (ADR 0004, ADR 0005)."""

import json
import re

from playwright.sync_api import FrameLocator, Page, expect

# Where a page's top edge sits, in pixels from the top of the viewer's scrolling area.
PAGE_TOP_ON_SCREEN = """([number]) => {
    const container = PDFViewerApplication.pdfViewer.container;
    const page = PDFViewerApplication.pdfViewer.getPageView(number - 1).div;
    return page.getBoundingClientRect().top - container.getBoundingClientRect().top;
}"""


def record_saves(page: Page) -> list[dict]:
    """Every Reading Position the page sends, in order, across reloads."""
    saves: list[dict] = []

    def on_request(request):
        if request.url.endswith("/position") and request.method in ("PUT", "POST"):
            saves.append(json.loads(request.post_data))

    page.on("request", on_request)
    return saves


def open_book(page: Page, title: str) -> FrameLocator:
    page.get_by_role("button", name=re.compile(f"^{title}")).click()
    viewer = page.frame_locator("#viewer")
    expect(viewer.locator('.page[data-page-number="1"]')).to_be_attached()
    return viewer


def viewer_eval(page: Page, script: str, *args):
    return page.frame_locator("#viewer").locator("body").evaluate(
        f"(_, args) => ({script})(args)", list(args)
    )


def scroll_to(page: Page, number: int, fraction: float) -> None:
    """Scroll so the top of the viewer is `fraction` of the way down page `number`."""
    viewer_eval(
        page,
        """([number, fraction]) => {
            const container = PDFViewerApplication.pdfViewer.container;
            const page = PDFViewerApplication.pdfViewer.getPageView(number - 1).div;
            const top = page.getBoundingClientRect().top - container.getBoundingClientRect().top;
            container.scrollTop += top + page.clientTop + fraction * page.clientHeight;
        }""",
        number,
        fraction,
    )


def wait_until_page_top_is(page: Page, number: int, expected: float) -> None:
    viewer_eval(
        page,
        f"""async ([number, expected]) => {{
            const topOf = {PAGE_TOP_ON_SCREEN};
            const deadline = performance.now() + 10000;
            while (Math.abs(topOf([number]) - expected) > 2) {{
                if (performance.now() > deadline) throw new Error(`page top is ${{topOf([number])}}, wanted ${{expected}}`);
                await new Promise(resolve => setTimeout(resolve, 50));
            }}
        }}""",
        number,
        expected,
    )


def wait_for_save(page: Page, saves: list[dict], predicate) -> dict:
    for _ in range(100):
        matching = [save for save in saves if predicate(save)]
        if matching:
            return matching[-1]
        page.wait_for_timeout(50)
    raise AssertionError(f"no matching save in {saves}")


def test_a_book_reopens_on_the_same_page_at_the_same_offset(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=20, text="Kim")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Kim")
    expect(page.frame_locator("#viewer").locator('.page[data-page-number="1"] .textLayer')).to_contain_text("Kim")

    scroll_to(page, 7, 0.4)
    page_7_top = viewer_eval(page, PAGE_TOP_ON_SCREEN, 7)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 7)

    page.reload()
    open_book(page, "Kim")

    wait_until_page_top_is(page, 7, page_7_top)
    assert all(save["locator"]["value"] != 1 for save in saves), saves
    # The viewer's own resume store is never used.
    assert page.evaluate("localStorage.getItem('pdfjs.history')") is None


def test_fit_width_is_still_fit_width_after_resizing_and_reopening(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=5, text="Kim")
    saves = record_saves(page)
    page.goto(serve())
    viewer = open_book(page, "Kim")

    viewer.locator("#scaleSelect").select_option("page-width")
    wait_for_save(page, saves, lambda save: save["zoom"] == "page-width")
    page.get_by_role("button", name="← Shelf").click()
    page.set_viewport_size({"width": 900, "height": 700})
    open_book(page, "Kim")

    expect(viewer.locator("#scaleSelect")).to_have_value("page-width")
    page_width = viewer_eval(page, "() => PDFViewerApplication.pdfViewer.currentScaleValue")
    assert page_width == "page-width"


def test_hiding_the_window_sends_the_latest_position_at_once(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10, text="Kim")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Kim")
    scroll_to(page, 3, 0.5)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 3)

    scroll_to(page, 5, 0.5)  # within 2 s of the last save, so it would normally wait
    page.wait_for_timeout(200)
    assert saves[-1]["locator"]["value"] == 3
    page.evaluate(
        """() => {
            Object.defineProperty(document, "visibilityState", { value: "hidden", configurable: true });
            document.dispatchEvent(new Event("visibilitychange"));
        }"""
    )

    page.wait_for_timeout(500)
    assert saves[-1]["locator"]["value"] == 5


def test_no_save_is_sent_when_nothing_has_changed(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=10, text="Kim")
    library.pdf("Fiction/Shogun.pdf", pages=10, text="Shogun")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Kim")
    scroll_to(page, 4, 0.3)
    page_4_top = viewer_eval(page, PAGE_TOP_ON_SCREEN, 4)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 4)
    page.wait_for_timeout(2500)  # let any throttled save go out
    page.get_by_role("button", name="← Shelf").click()
    saves.clear()

    open_book(page, "Kim")  # restored, then left alone
    wait_until_page_top_is(page, 4, page_4_top)
    page.wait_for_timeout(2500)
    page.get_by_role("button", name="← Shelf").click()
    open_book(page, "Shogun")  # never read, and left at its start
    expect(page.frame_locator("#viewer").locator(".textLayer").first).to_contain_text("Shogun")
    page.wait_for_timeout(2500)
    page.get_by_role("button", name="← Shelf").click()

    assert saves == []


def test_each_book_keeps_its_own_zoom(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=5, text="Kim")
    library.pdf("Fiction/Shogun.pdf", pages=5, text="Shogun")
    saves = record_saves(page)
    page.goto(serve())
    for title, zoom in (("Kim", "page-fit"), ("Shogun", "1.5")):
        open_book(page, title).locator("#scaleSelect").select_option(zoom)
        wait_for_save(page, saves, lambda save, zoom=zoom: str(save["zoom"]) in (zoom, "150"))
        page.get_by_role("button", name="← Shelf").click()

    for title, zoom in (("Kim", "page-fit"), ("Shogun", "1.5")):
        expect(open_book(page, title).locator("#scaleSelect")).to_have_value(zoom)
        page.get_by_role("button", name="← Shelf").click()
