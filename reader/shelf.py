"""Narrowing the Shelf down: its Categories, the Category filter, the search, and the
Reading Status filter.

A Book is in every Category one of its Book Files is in. Search is a case-insensitive
substring match over what each of the Book's Book Files says about it: its Title, its
Author, its Category, and each of its folder names on its own, never the rest of the
file name. Case is ignored by casefolding, as a person typing would expect, not as
Windows compares paths; Categories differing only in case are one Category.
"""

from pathlib import PurePosixPath

from reader.reading_status import ReadingStatus
from reader.scanner import UNCATEGORIZED
from reader.store import StoredBook
from reader.titles import book_name


def categories(books: list[StoredBook]) -> list[str]:
    """Every Category that has a Book on the Shelf, by name, with Uncategorized last.
    Of names differing only in case, one stands for them all."""
    names = sorted(
        {category for book in books for category in book.categories},
        key=lambda name: (name == UNCATEGORIZED, name.casefold(), name),
    )
    distinct: dict[str, str] = {}
    for name in names:
        distinct.setdefault(name.casefold(), name)
    return list(distinct.values())


def category_counts(books: list[StoredBook]) -> list[tuple[str, int]]:
    """Every Category as `categories` lists it, with how many Books are in it. A Book in
    two Categories counts in both."""
    return [(name, len(narrowed(books, name, None, None))) for name in categories(books)]


def narrowed(
    books: list[StoredBook], category: str | None, search: str | None, status: ReadingStatus | None
) -> list[StoredBook]:
    """The Books in `category` that match `search` and have the Reading Status `status`;
    any may be left out, and a blank search matches everything."""
    if status:
        books = [book for book in books if book.reading_status == status]
    if category:
        wanted = category.casefold()
        books = [book for book in books if any(c.casefold() == wanted for c in book.categories)]
    needle = (search or "").strip().casefold()
    if needle:
        books = [book for book in books if any(needle in text.casefold() for text in _searchable(book))]
    return books


def _searchable(book: StoredBook) -> set[str]:
    texts = set(book.categories)  # Uncategorized has no folder, but its cards name it
    for rel_path in book.rel_paths:
        name = book_name(rel_path)
        texts.add(name.title)
        if name.author:
            texts.add(name.author)
        texts.update(PurePosixPath(rel_path).parent.parts)
    return texts
