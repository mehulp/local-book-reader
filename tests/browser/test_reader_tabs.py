"""Reader Tabs: several Books open in one window, and the same tabs on the next launch."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import (
    ACTIVE_VIEWER,
    LIVE_VIEWERS,
    close_book,
    open_book,
    reader_tab,
    shelf_card,
    show_shelf,
    tab_titles,
)
from tests.browser.test_reading_position import (
    PAGE_TOP_ON_SCREEN,
    record_saves,
    scroll_to,
    viewer_eval,
    wait_for_save,
    wait_until_page_top_is,
)


def books(library, *titles: str, pages: int = 20) -> None:
    for title in titles:
        library.pdf(f"Fiction/{title}.pdf", pages=pages, text=title)


def read_to(page: Page, number: int, fraction: float) -> float:
    """Scroll the active Book to `fraction` down page `number`; return where that page's
    top then sits on screen."""
    scroll_to(page, number, fraction)
    page.wait_for_timeout(200)  # let the viewer take in the scroll
    return viewer_eval(page, PAGE_TOP_ON_SCREEN, number)


def wait_for_tab_set(page: Page, base_url: str, expected: dict) -> None:
    for _ in range(100):
        if page.request.get(f"{base_url}/api/reader-tabs").json() == expected:
            return
        page.wait_for_timeout(50)
    raise AssertionError(f"tab set never became {expected}")


def test_each_book_has_its_own_tab_and_keeps_its_own_place(page: Page, library, serve):
    books(library, "Kim", "Shogun", "Sapiens")
    page.goto(serve())

    open_book(page, "Kim")
    kim_top = read_to(page, 5, 0.3)
    open_book(page, "Shogun")
    shogun_top = read_to(page, 9, 0.5)
    open_book(page, "Sapiens")
    sapiens_top = read_to(page, 13, 0.7)

    assert tab_titles(page) == ["Shelf", "Kim", "Shogun", "Sapiens"]
    # Shogun's viewer stayed live, hidden; Kim's was discarded and is rebuilt; then
    # Shogun's is still live, and Sapiens's has been discarded in turn.
    for title, number, top in (
        ("Shogun", 9, shogun_top),
        ("Kim", 5, kim_top),
        ("Shogun", 9, shogun_top),
        ("Sapiens", 13, sapiens_top),
    ):
        reader_tab(page, title).click()
        expect(reader_tab(page, title)).to_have_attribute("aria-selected", "true")
        wait_until_page_top_is(page, number, top)


def test_opening_a_book_that_is_already_open_activates_its_tab(page: Page, library, serve):
    books(library, "Kim", "Shogun")
    page.goto(serve())
    open_book(page, "Kim")
    open_book(page, "Shogun")

    open_book(page, "Kim")

    assert tab_titles(page) == ["Shelf", "Kim", "Shogun"]
    expect(reader_tab(page, "Kim")).to_have_attribute("aria-selected", "true")
    expect(page.locator(ACTIVE_VIEWER)).to_have_attribute("title", "Kim: viewer")


def test_closing_a_tab_removes_it_and_saves_its_last_place(page: Page, library, serve):
    books(library, "Kim", "Shogun")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Shogun")
    open_book(page, "Kim")
    read_to(page, 3, 0.5)
    wait_for_save(page, saves, lambda save: save["locator"]["value"] == 3)
    read_to(page, 6, 0.5)  # within 2 s of that save, so it would normally wait

    close_book(page, "Kim")

    page.wait_for_timeout(500)
    assert saves[-1]["locator"]["value"] == 6
    assert tab_titles(page) == ["Shelf", "Shogun"]
    expect(reader_tab(page, "Shogun")).to_have_attribute("aria-selected", "true")


def test_after_a_reload_the_same_tabs_come_back_with_only_the_active_one_loaded(
    page: Page, library, serve
):
    books(library, "Kim", "Shogun", "Sapiens")
    base_url = serve()
    page.goto(base_url)
    for title in ("Kim", "Shogun", "Sapiens"):
        open_book(page, title)
    reader_tab(page, "Shogun").click()
    book_ids = page.request.get(f"{base_url}/api/books").json()["books"]
    by_title = {book["title"]: book["book_id"] for book in book_ids}
    wait_for_tab_set(
        page,
        base_url,
        {"book_ids": [by_title["Kim"], by_title["Shogun"], by_title["Sapiens"]], "active": by_title["Shogun"]},
    )

    page.reload()

    expect(reader_tab(page, "Shogun")).to_have_attribute("aria-selected", "true")
    assert tab_titles(page) == ["Shelf", "Kim", "Shogun", "Sapiens"]
    expect(page.locator(LIVE_VIEWERS)).to_have_count(1)
    expect(page.locator(ACTIVE_VIEWER)).to_have_attribute("title", "Shogun: viewer")


def test_at_most_two_viewers_are_live_and_a_discarded_tab_reopens_at_its_place(
    page: Page, library, serve
):
    books(library, "Kim", "Shogun", "Sapiens", "Dune")
    page.goto(serve())
    open_book(page, "Kim")
    kim_top = read_to(page, 7, 0.4)

    for title in ("Shogun", "Sapiens", "Dune"):
        open_book(page, title)
        expect(page.locator(LIVE_VIEWERS)).to_have_count(2)
    show_shelf(page)
    expect(page.locator(LIVE_VIEWERS)).to_have_count(2)

    reader_tab(page, "Kim").click()

    expect(page.locator(LIVE_VIEWERS)).to_have_count(2)
    wait_until_page_top_is(page, 7, kim_top)


def test_books_in_the_background_keep_their_place_and_send_no_saves_on_resize(
    page: Page, library, serve
):
    books(library, "Kim", "Shogun")
    saves = record_saves(page)
    page.goto(serve())
    open_book(page, "Kim")
    open_book(page, "Shogun").locator("#scaleSelect").select_option("page-width")
    shogun_top = read_to(page, 9, 0.5)
    page.wait_for_timeout(2500)  # let any throttled save go out
    show_shelf(page)
    saves.clear()

    page.set_viewport_size({"width": 900, "height": 700})
    page.wait_for_timeout(1000)
    page.set_viewport_size({"width": 1280, "height": 720})
    page.wait_for_timeout(2500)

    assert saves == []
    reader_tab(page, "Shogun").click()
    wait_until_page_top_is(page, 9, shogun_top)


def put_position(page: Page, base_url: str, book_id: str, number: int, fraction: float) -> None:
    response = page.request.put(
        f"{base_url}/api/books/{book_id}/position",
        data={
            "format": "pdf",
            "locator": {"type": "page", "value": number},
            "zoom": "auto",
            "scroll_ratio": fraction,
            "writer": "an-earlier-session",
            "sequence": 1,
        },
    )
    assert response.status == 204


def wait_until_reading(page: Page, number: int, fraction: float) -> None:
    """Wait until the top of the active viewer is `fraction` of the way down page `number`."""
    viewer_eval(
        page,
        """async ([number, fraction]) => {
            const at = () => {
                try {
                    const container = PDFViewerApplication.pdfViewer.container;
                    const page = PDFViewerApplication.pdfViewer.getPageView(number - 1).div;
                    const top = page.getBoundingClientRect().top - container.getBoundingClientRect().top;
                    return -(top + page.clientTop) / page.clientHeight;
                } catch { return NaN; }
            };
            const deadline = performance.now() + 10000;
            while (!(Math.abs(at() - fraction) < 0.01)) {
                if (performance.now() > deadline) throw new Error(`at ${at()} of page ${number}`);
                await new Promise(resolve => setTimeout(resolve, 50));
            }
        }""",
        number,
        fraction,
    )


def book_ids(page: Page, base_url: str) -> dict[str, str]:
    return {book["title"]: book["book_id"] for book in page.request.get(f"{base_url}/api/books").json()["books"]}


def test_a_book_left_before_its_viewer_finished_loading_still_opens_at_its_place(
    page: Page, library, serve
):
    books(library, "Kim", pages=30)
    saves = record_saves(page)
    base_url = serve()
    page.goto(base_url)
    put_position(page, base_url, book_ids(page, base_url)["Kim"], 12, 0.5)

    shelf_card(page, "Kim").click()
    show_shelf(page)  # straight away: the viewer is still loading, now hidden
    page.wait_for_timeout(1500)
    reader_tab(page, "Kim").click()

    wait_until_reading(page, 12, 0.5)
    page.wait_for_timeout(2500)
    assert saves == []


def test_tabs_are_kept_when_they_cannot_be_read_at_launch(page: Page, library, serve):
    books(library, "Kim", "Shogun")
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    open_book(page, "Shogun")
    ids = book_ids(page, base_url)
    saved = {"book_ids": [ids["Kim"], ids["Shogun"]], "active": ids["Shogun"]}
    wait_for_tab_set(page, base_url, saved)

    page.route("**/api/reader-tabs", lambda route: route.fulfill(status=500) if route.request.method == "GET" else route.fallback())
    page.reload()
    expect(shelf_card(page, "Kim")).to_be_visible()
    page.wait_for_timeout(500)

    assert page.request.get(f"{base_url}/api/reader-tabs").json() == saved


def test_the_shelf_waits_for_the_open_tabs_so_a_book_never_gets_two(page: Page, library, serve):
    books(library, "Kim", "Shogun")
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    open_book(page, "Shogun")
    ids = book_ids(page, base_url)
    wait_for_tab_set(page, base_url, {"book_ids": [ids["Kim"], ids["Shogun"]], "active": ids["Shogun"]})
    held = []
    page.route("**/api/reader-tabs", lambda route: held.append(route) if route.request.method == "GET" else route.fallback())

    page.reload()
    page.wait_for_timeout(500)
    expect(page.locator("#books").get_by_role("button")).to_have_count(0)  # not clickable yet
    assert len(held) == 1
    held[0].continue_()
    open_book(page, "Kim")

    assert tab_titles(page) == ["Shelf", "Kim", "Shogun"]
    expect(reader_tab(page, "Kim")).to_have_attribute("aria-selected", "true")
    wait_for_tab_set(page, base_url, {"book_ids": [ids["Kim"], ids["Shogun"]], "active": ids["Kim"]})


def test_a_missing_books_tab_comes_back_with_its_file(page: Page, library, serve, tmp_path):
    books(library, "Kim", "Shogun", "Sapiens")
    base_url = serve()
    page.goto(base_url)
    open_book(page, "Kim")
    open_book(page, "Shogun")
    ids = book_ids(page, base_url)
    wait_for_tab_set(page, base_url, {"book_ids": [ids["Kim"], ids["Shogun"]], "active": ids["Shogun"]})

    kim = library.root / "Fiction/Kim.pdf"
    kim.rename(tmp_path / "Kim.pdf")  # e.g. its folder moved off the drive for a while
    base_url = serve()  # the next launch scans the Library again
    page.goto(base_url)
    expect(reader_tab(page, "Shogun")).to_have_attribute("aria-selected", "true")
    assert tab_titles(page) == ["Shelf", "Shogun"]
    open_book(page, "Sapiens")  # a change, so the tab set is saved again
    page.wait_for_timeout(500)

    (tmp_path / "Kim.pdf").rename(kim)
    base_url = serve()
    page.goto(base_url)

    expect(reader_tab(page, "Kim")).to_be_visible()
    assert set(tab_titles(page)) == {"Shelf", "Kim", "Shogun", "Sapiens"}
