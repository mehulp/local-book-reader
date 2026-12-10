"""Narrowing the Shelf down: its Categories, the Category filter and the search.

A Book is in every Category one of its Book Files is in. Search is a case-insensitive
substring match over the Title, the Author and the folders of each Book File (Category
included), never the rest of the file name. Case is ignored by casefolding, as a person
typing would expect, not as Windows compares paths.
"""

from pathlib import PurePosixPath

from reader.scanner import UNCATEGORIZED
from reader.store import StoredBook
from reader.titles import book_name


def categories(books: list[StoredBook]) -> list[str]:
    """Every Category that has a Book on the Shelf, by name, with Uncategorized last."""
    names = {category for book in books for category in book.categories}
    return sorted(names, key=lambda name: (name == UNCATEGORIZED, name.casefold(), name))


def narrowed(books: list[StoredBook], category: str | None, search: str | None) -> list[StoredBook]:
    """The Books in `category` that match `search`; either may be left out, and a blank
    search matches everything."""
    if category:
        wanted = category.casefold()
        books = [book for book in books if any(c.casefold() == wanted for c in book.categories)]
    needle = (search or "").strip().casefold()
    if needle:
        books = [book for book in books if any(needle in text.casefold() for text in _searchable(book))]
    return books


def _searchable(book: StoredBook) -> list[str]:
    name = book_name(book.rel_paths[0])  # what the Shelf shows for it
    folders = [str(PurePosixPath(rel_path).parent) for rel_path in book.rel_paths]
    return [name.title, name.author or "", *(folder for folder in folders if folder != ".")]
