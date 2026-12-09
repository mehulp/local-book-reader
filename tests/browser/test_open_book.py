from playwright.sync_api import Page, expect

from tests.browser.reader_ui import ACTIVE_VIEWER, active_viewer, shelf_card


def test_clicking_a_book_on_the_shelf_shows_its_first_page(page: Page, library, serve):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf", pages=3, text="Kim")
    library.pdf("Non-fiction/Sapiens - Yuval Noah Harari_498pages.pdf")

    page.goto(serve())
    shelf_card(page, "Kim").click()

    first_page = active_viewer(page).locator('.page[data-page-number="1"]')
    expect(first_page.locator("canvas")).to_be_visible()
    expect(first_page.locator(".textLayer")).to_contain_text("Kim - page 1")


def test_the_viewer_loads_in_ranges_and_keeps_no_history_of_its_own(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=20, text="Kim")

    page.goto(serve())
    shelf_card(page, "Kim").click()
    viewer = active_viewer(page)
    expect(viewer.locator('.page[data-page-number="1"] .textLayer')).to_contain_text("Kim - page 1")

    # Move around so the stock viewer would normally record where we are.
    viewer.locator("#viewerContainer").evaluate("container => container.scrollTop = 3000")
    expect(viewer.locator('.page[data-page-number="4"] .textLayer')).to_contain_text("Kim - page 4")
    page.wait_for_timeout(500)

    options = viewer.locator("body").evaluate(
        """() => Object.fromEntries(
            ["disableRange", "disableStream", "disableAutoFetch", "disableHistory", "viewOnLoad"]
                .map(name => [name, window.PDFViewerApplicationOptions.get(name)]))"""
    )
    assert options == {
        "disableRange": False,
        "disableStream": True,
        "disableAutoFetch": True,
        "disableHistory": True,
        "viewOnLoad": 1,
    }
    # The viewer shares this origin's localStorage; its resume store must never appear.
    assert page.evaluate("localStorage.getItem('pdfjs.history')") is None


def test_the_viewer_fills_the_window_below_the_tabs(page: Page, library, serve):
    library.pdf("Fiction/Kim.pdf", pages=3, text="Kim")
    page.set_viewport_size({"width": 1100, "height": 650})
    page.goto(serve())

    shelf_card(page, "Kim").click()

    viewer = page.locator(ACTIVE_VIEWER).bounding_box()
    tabs = page.get_by_role("tablist", name="Reader Tabs").bounding_box()
    assert viewer["width"] == 1100
    assert viewer["y"] >= tabs["y"] + tabs["height"]
    assert viewer["y"] + viewer["height"] == 650
