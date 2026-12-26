"""How browser tests find their way around the reader: the Shelf, its cards, the Reader
Tabs, the viewer of the active tab, its Bookmarks panel and the Dictionary."""

import re

from playwright.sync_api import FrameLocator, Locator, Page, expect

ACTIVE_VIEWER = "iframe.viewer:not([hidden])"
LIVE_VIEWERS = "iframe.viewer"
PORTRAIT = {"width": 820, "height": 1180}  # an iPad Air's screen, in CSS pixels
# In the viewer: a Range around the words on page `number`, or null.
RANGE_OF = """(words, number) => {
    for (const span of document.querySelectorAll(`.page[data-page-number="${number}"] .textLayer span`)) {
        const text = span.firstChild;
        const at = text?.data?.indexOf(words) ?? -1;
        if (at < 0) continue;
        const range = document.createRange();
        range.setStart(text, at);
        range.setEnd(text, at + words.length);
        return range;
    }
    return null;
}"""


def shelf_card(page: Page, title: str) -> Locator:
    return page.locator("#books").get_by_role("button", name=re.compile(f"^{re.escape(title)}"))


def active_viewer(page: Page) -> FrameLocator:
    return page.frame_locator(ACTIVE_VIEWER)


def open_book(page: Page, title: str) -> FrameLocator:
    """Click the Book's card on the Shelf, from wherever the reader is, and wait for its
    viewer to lay out its pages."""
    show_shelf(page)
    shelf_card(page, title).click()
    viewer = active_viewer(page)
    expect(viewer.locator('.page[data-page-number="1"]')).to_be_attached()
    return viewer


def show_shelf(page: Page) -> None:
    page.get_by_role("tab", name="Shelf", exact=True).click()


def reader_tab(page: Page, title: str) -> Locator:
    return page.get_by_role("tab", name=title, exact=True)


def close_book(page: Page, title: str) -> None:
    page.get_by_role("button", name=f"Close {title}", exact=True).click()


def tab_titles(page: Page) -> list[str]:
    return page.get_by_role("tablist", name="Reader Tabs").get_by_role("tab").all_inner_texts()


def continue_reading(page: Page) -> Locator:
    return page.get_by_role("region", name="Continue Reading")


def continue_card(page: Page, title: str) -> Locator:
    return continue_reading(page).get_by_role("button", name=re.compile(f"^{re.escape(title)}"))


def continue_item(page: Page, title: str) -> Locator:
    """A Book's Continue Reading card with its action beside it."""
    title_first = page.get_by_role("button", name=re.compile(f"^{re.escape(title)}"))  # relative, as filter needs
    return continue_reading(page).locator(".continue-item").filter(has=title_first)


def book_titled(page: Page, base_url: str, title: str) -> dict:
    """The Book with this Title, as the Shelf's API lists it."""
    return next(book for book in page.request.get(f"{base_url}/api/books").json()["books"] if book["title"] == title)


def save_reading_position(
    page: Page, base_url: str, book: dict, page_number: int, scroll_ratio: float = 0.0, sequence: int = 1
) -> None:
    """Save a Reading Position for the Book (as the Shelf's API lists it), as a page
    would, before the test opens the reader."""
    position = {
        "format": "pdf",
        "locator": {"type": "page", "value": page_number},
        "zoom": "auto",
        "scroll_ratio": scroll_ratio,
        "writer": "test",
        "sequence": sequence,
    }
    assert page.request.put(f"{base_url}{book['position_url']}", data=position).ok


def bookmark(page: Page, base_url: str, title: str, number: int, label: str, note: str | None = None) -> None:
    """Bookmark a page of the Book through the API, before the test opens the reader."""
    book = book_titled(page, base_url, title)
    body = {"format": "pdf", "locator": {"type": "page", "value": number}, "label": label}
    if note is not None:
        body["note"] = note
    assert page.request.post(f"{base_url}/api/books/{book['book_id']}/bookmarks", data=body).ok


def bookmarks_panel(page: Page) -> Locator:
    return page.get_by_role("complementary", name="Bookmarks")


def open_bookmarks_panel(page: Page) -> None:
    page.get_by_role("button", name="Bookmarks", exact=True).click()
    expect(bookmarks_panel(page)).to_be_visible()


def bookmark_rows(page: Page) -> Locator:
    return bookmarks_panel(page).get_by_role("listitem")


def dictionary_popover(page: Page) -> Locator:
    return page.get_by_role("dialog", name="Dictionary")


def viewer_eval(page: Page, script: str, *args):
    """Run `script`, a JS function given `args` as an array, in the active viewer's window."""
    return active_viewer(page).locator("body").evaluate(f"(_, args) => ({script})(args)", list(args))


def words_at(page: Page, words: str, number: int = 1) -> dict:
    """Where the words are on page `number` of the active viewer, in our page's coordinates."""
    expect(active_viewer(page).locator(f'.page[data-page-number="{number}"] .textLayer span', has_text=words)).to_be_attached()
    box = viewer_eval(
        page,
        f"""([words, number]) => {{
            const r = ({RANGE_OF})(words, number).getBoundingClientRect();
            return {{ x: r.left, y: r.top, width: r.width, height: r.height }};
        }}""",
        words,
        number,
    )
    frame = page.locator(ACTIVE_VIEWER).bounding_box()
    return {**box, "x": box["x"] + frame["x"], "y": box["y"] + frame["y"]}


def select_in_viewer(page: Page, words: str, number: int = 1) -> None:
    """Select the words on page `number`'s text layer, as a long press and drag by touch would."""
    viewer_eval(
        page,
        f"""([words, number]) => {{
            const range = ({RANGE_OF})(words, number);
            if (!range) throw new Error(`no ${{words}} in page ${{number}}'s text layer`);
            getSelection().removeAllRanges();
            getSelection().addRange(range);
        }}""",
        words,
        number,
    )


def hold_position_saves(page: Page) -> list:
    """From now on, Reading Position saves wait here until the test lets them go."""
    held = []
    page.route(
        "**/position",
        lambda route: held.append(route) if route.request.method != "GET" else route.fallback(),
    )
    return held


def let_go(held: list) -> None:
    for route in held:
        route.continue_()


def book_mode_button(page: Page) -> Locator:
    return page.get_by_role("button", name="Book Mode", exact=True)


def book_mode(page: Page) -> Locator:
    return page.get_by_role("region", name="Book Mode")


def spread(page: Page) -> Locator:
    """The pages Book Mode is showing, named such as "Page 1 of 9" or "Pages 2–3 of 9"."""
    return book_mode(page).get_by_role("img")


def shows(page: Page, pages: str) -> None:
    """Book Mode shows these pages, and has drawn those a turn either way would need."""
    expect(spread(page)).to_have_accessible_name(pages)
    expect(book_mode(page)).to_have_attribute("data-ready", "true")


def enter_book_mode(page: Page) -> None:
    book_mode_button(page).click()
    expect(spread(page)).to_be_visible()
    expect(book_mode(page)).to_have_attribute("data-ready", "true")
