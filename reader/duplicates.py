"""Books that share a Title and Author (#23): a light tidy-up tool, not a model of Works.

A set is worked out whenever it's asked for, never stored: two or more Books on the
Shelf whose Title and Author match, ignoring case (Books with no Author match on Title
alone). Byte-identical Book Files are one Book already, so never a set.
"""

from reader.book_facts import BookFacts
from reader.store import ReaderStateStore, StoredBook
from reader.titles import BookName, book_name


def duplicate_sets(books: list[StoredBook]) -> list[tuple[BookName, list[StoredBook]]]:
    """Every set, by Title then Author. A Book with no Author joins each set of its Title,
    so it may be in more than one; Books with no Author and no other Book of their Title
    form a set of their own. A set's Books are in the order of their Book Files' paths,
    and the set takes its Title from the first and its Author from the first that has
    one."""
    by_title: dict[str, list[tuple[BookName, StoredBook]]] = {}
    for book in books:
        name = book_name(book.rel_paths[0])
        by_title.setdefault(name.title.casefold(), []).append((name, book))
    found = []
    for named in by_title.values():
        authorless = [book for name, book in named if not name.author]
        by_author: dict[str, list[StoredBook]] = {}
        for name, book in named:
            if name.author:
                by_author.setdefault(name.author.casefold(), []).append(book)
        for members in [group + authorless for group in by_author.values()] or [authorless]:
            if len(members) > 1:
                members.sort(key=lambda book: (book.rel_paths[0].casefold(), book.rel_paths[0]))
                names = [book_name(book.rel_paths[0]) for book in members]
                author = next((name.author for name in names if name.author), None)
                found.append((BookName(names[0].title, author), members))
    return sorted(found, key=lambda entry: (entry[0].title.casefold(), (entry[0].author or "").casefold()))


def set_of(books: list[StoredBook], book_id: str) -> list[StoredBook]:
    """Every Book in a set with this one, itself included; empty if it's in none."""
    members: dict[str, StoredBook] = {}
    for _, group in duplicate_sets(books):
        if any(book.book_id == book_id for book in group):
            members.update((book.book_id, book) for book in group)
    return list(members.values())


ALIKE = 1.10  # numbers within 10% of each other are alike; further apart, they differ a lot


def suggest(facts: dict[str, BookFacts | None]) -> tuple[str | None, str]:
    """Which Book of a set to keep, by Book ID, and why; or None and why not. `facts`
    holds each Book's facts, None for an unreadable one.

    Prefer a text PDF over a scan, then a sharper scan over a blurrier one, then more
    bookmarks. Where page counts, or the amount of text in any two text PDFs, differ a
    lot, the copies may not hold the same content: then look at both rather than pick."""
    readable = {book_id: found for book_id, found in facts.items() if found is not None}
    if not readable:
        return None, "None of them can be opened."
    if len(readable) == 1 and len(facts) > 1:
        return next(iter(readable)), "It's the only copy that can be opened."
    pages = sorted({found.page_count for found in readable.values()})
    if _differ(pages):
        return None, f"Look at both: their page counts differ a lot ({_listed(pages)})."
    text_chars = [found.text_chars for found in readable.values() if found.kind == "text"]
    if len(text_chars) > 1 and _differ(text_chars):
        return None, "Look at both: one holds much more text than another, perhaps notes or an index."

    candidates = readable
    texts = {book_id: found for book_id, found in candidates.items() if found.kind == "text"}
    if texts and len(texts) < len(candidates):
        candidates = texts
        if len(candidates) == 1:
            return next(iter(candidates)), "It's a text PDF: sharp at any zoom, searchable, and smaller than a scan."
    if all(found.kind == "scan" for found in candidates.values()):
        dpis = [found.scan_dpi or 0 for found in candidates.values()]
        sharp = {k: found for k, found in candidates.items() if (found.scan_dpi or 0) * ALIKE >= max(dpis)}
        if len(sharp) < len(candidates):
            candidates = sharp
            if len(candidates) == 1:
                return next(iter(candidates)), f"It's the sharper scan ({max(dpis)} dpi against {min(dpis)} dpi)."
    most = max(found.bookmarks for found in candidates.values())
    marked = [book_id for book_id, found in candidates.items() if found.bookmarks == most]
    if len(marked) == 1 and len(candidates) > 1:
        fewer = max(found.bookmarks for book_id, found in candidates.items() if book_id != marked[0])
        return marked[0], f"It has more bookmarks ({most} against {fewer})."
    return None, "They look alike: keep either."


def _differ(numbers: list[int]) -> bool:
    return max(numbers) > min(numbers) * ALIKE


def _listed(numbers: list[int]) -> str:
    return ", ".join(map(str, numbers[:-1])) + f" and {numbers[-1]}" if len(numbers) > 1 else str(numbers[0])


def carry_over_target(store: ReaderStateStore, book_id: str) -> str | None:
    """The Book that may take over this one's place when it moves out, if any: only when
    this one has been started, exactly one other Book is left in its set, and that one
    hasn't been. Page numbers may not line up across editions, so it's only ever done
    when asked."""
    others = [book for book in set_of(store.books_with_files(), book_id) if book.book_id != book_id]
    place = store.position(book_id)
    if len(others) != 1 or place is None or not place.started or place.locator_type != "page":
        return None
    kept = store.position(others[0].book_id)
    return None if kept is not None and kept.started else others[0].book_id


def carry_place_over(store: ReaderStateStore, from_book_id: str, to_book_id: str, writer: str) -> bool:
    """Give the kept Book the same page, from its top, at the viewer's own zoom, unless it
    has been started meanwhile. Whether it was carried over."""
    kept = store.book(to_book_id)
    return store.carry_position_over(from_book_id, to_book_id, kept.page_count if kept else None, writer)
