"""The Duplicates view: sets of Books sharing a Title and Author, compared side by side,
and the unwanted copy moved to the Duplicates folder (#23, ADR 0006)."""

from playwright.sync_api import Page, expect

from tests.browser.reader_ui import reader_tab, shelf_card, show_shelf


def build(library):
    library.pdf("Fiction/The Stranger - Albert Camus.pdf", pages=4, bookmarks=3)
    library.scanned_pdf("Fiction/Scans/The Stranger - Albert Camus (2).pdf", pages=4, dpi=72)
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf")


def open_duplicates(page: Page):
    page.get_by_role("button", name="Duplicates", exact=True).click()
    view = page.get_by_role("dialog", name="Duplicates")
    expect(view).to_be_visible()
    return view


def test_a_set_is_compared_side_by_side_with_a_suggestion(page: Page, library, serve):
    build(library)
    page.goto(serve())
    view = open_duplicates(page)

    expect(view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies")).to_be_visible()
    view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies").click()

    table = view.get_by_role("table")
    expect(table.get_by_role("columnheader")).to_contain_text(
        ["Fiction/Scans/The Stranger - Albert Camus (2).pdf", "Fiction/The Stranger - Albert Camus.pdf"]
    )
    expect(table.get_by_role("row", name="Pages are").get_by_role("cell")).to_have_text(["Scanned pictures", "Text"])
    expect(table.get_by_role("row", name="Scan resolution")).to_contain_text("72 dpi")
    expect(table.get_by_role("row", name="Bookmarks")).to_contain_text("3")
    expect(view.locator("#suggestion")).to_contain_text("Keep Fiction/The Stranger - Albert Camus.pdf")
    expect(view.locator("#suggestion")).to_contain_text("text PDF")


def test_a_copy_opens_from_the_comparison(page: Page, library, serve):
    build(library)
    page.goto(serve())
    view = open_duplicates(page)
    view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies").click()

    view.get_by_role("button", name="Open Fiction/Scans/The Stranger - Albert Camus (2).pdf").click()

    expect(view).to_be_hidden()
    expect(reader_tab(page, "The Stranger")).to_have_attribute("aria-selected", "true")


def test_the_unwanted_copy_moves_to_duplicates_and_can_be_undone(page: Page, library, serve):
    build(library)
    page.goto(serve())
    view = open_duplicates(page)
    view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies").click()

    view.get_by_role("button", name="Move Fiction/Scans/The Stranger - Albert Camus (2).pdf to Duplicates").click()
    confirmation = page.get_by_role("dialog", name="Move The Stranger to Duplicates?")
    expect(confirmation.get_by_role("listitem")).to_have_text(
        ["Fiction/Scans/The Stranger - Albert Camus (2).pdf → Duplicates/The Stranger - Albert Camus (2).pdf"]
    )
    expect(confirmation.get_by_role("checkbox")).to_be_hidden()  # not started: no place to carry over
    confirmation.get_by_role("button", name="Move to Duplicates").click()

    expect(confirmation).to_be_hidden()
    expect(view).to_contain_text("No Books share a Title and Author.")
    assert (library.root / "Duplicates/The Stranger - Albert Camus (2).pdf").is_file()
    view.get_by_role("button", name="Close").click()
    expect(shelf_card(page, "The Stranger")).to_have_count(1)
    page.locator("#move-notice").get_by_role("button", name="Undo").click()
    expect(shelf_card(page, "The Stranger")).to_have_count(2)


def test_the_place_is_carried_over_only_when_ticked(page: Page, library, serve):
    build(library)
    base_url = serve()
    books = page.request.get(f"{base_url}/api/duplicates").json()["sets"][0]["books"]
    scan = next(b for b in books if page.request.get(f"{base_url}/api/books/{b['book_id']}/facts").json()["kind"] == "scan")
    text_pdf = next(b for b in books if b is not scan)
    position = {"format": "pdf", "locator": {"type": "page", "value": 3}, "zoom": "auto", "scroll_ratio": 0.5,
                "writer": "test", "sequence": 1}
    assert page.request.put(f"{base_url}{scan['position_url']}", data=position).ok
    page.goto(base_url)
    view = open_duplicates(page)
    view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies").click()

    view.get_by_role("button", name="Move Fiction/Scans/The Stranger - Albert Camus (2).pdf to Duplicates").click()
    confirmation = page.get_by_role("dialog", name="Move The Stranger to Duplicates?")
    checkbox = confirmation.get_by_role("checkbox", name="Carry my place (page 3) over to the copy I'm keeping")
    expect(checkbox).not_to_be_checked()
    checkbox.check()
    confirmation.get_by_role("button", name="Move to Duplicates").click()
    expect(confirmation).to_be_hidden()

    carried = page.request.get(f"{base_url}{text_pdf['position_url']}").json()["position"]
    assert carried["locator"] == {"type": "page", "value": 3}


def test_a_carried_over_place_is_not_lost_to_the_kept_copys_open_tab(page: Page, library, serve):
    build(library)
    base_url = serve()
    books = page.request.get(f"{base_url}/api/duplicates").json()["sets"][0]["books"]
    scan, text_pdf = books  # in the order of their paths: Fiction/Scans/… first
    position = {"format": "pdf", "locator": {"type": "page", "value": 3}, "zoom": "auto", "scroll_ratio": 0.5,
                "writer": "test", "sequence": 1}
    assert page.request.put(f"{base_url}{scan['position_url']}", data=position).ok
    page.goto(base_url)
    view = open_duplicates(page)
    view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies").click()
    view.get_by_role("button", name="Open Fiction/The Stranger - Albert Camus.pdf").click()
    expect(reader_tab(page, "The Stranger")).to_have_attribute("aria-selected", "true")
    page.wait_for_timeout(500)  # the viewer is up, and saves its place on page 1

    show_shelf(page)
    view = open_duplicates(page)
    view.get_by_role("button", name="The Stranger · Albert Camus · 2 copies").click()
    view.get_by_role("button", name="Move Fiction/Scans/The Stranger - Albert Camus (2).pdf to Duplicates").click()
    confirmation = page.get_by_role("dialog", name="Move The Stranger to Duplicates?")
    confirmation.get_by_role("checkbox").check()
    confirmation.get_by_role("button", name="Move to Duplicates").click()
    expect(confirmation).to_be_hidden()

    expect(reader_tab(page, "The Stranger")).to_have_count(0)  # closed first, so it can't save over the place

    carried = page.request.get(f"{base_url}{text_pdf['position_url']}").json()["position"]
    assert carried["locator"] == {"type": "page", "value": 3}
