"""Bookmarks as the API sees them (#38, #39): a page in a Book, saved with a short label
and maybe a Note.

A Bookmark's Locator is typed, as a Reading Position's is (ADR 0005), and fixed once it
is made. Without a label, it is labelled by its page. A Note is plain text: no rich text
or Markdown, and empty for none.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from reader.positions import PageLocator, locator_to_api, timestamp
from reader.store import StoredBookmark

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=20_000)]


class NewBookmark(BaseModel):
    format: Literal["pdf"]
    locator: PageLocator
    label: Label | None = None  # None: "Page N"
    note: Note = ""

    def to_stored(self, now: datetime) -> StoredBookmark:
        """The Bookmark as the Reader State keeps it; the store gives it its id."""
        made_at = timestamp(now)
        return StoredBookmark(
            bookmark_id=None,
            format=self.format,
            locator_type=self.locator.type,
            locator_value=str(self.locator.value),
            label=label_or_page(self.label, self.locator.value),
            note=self.note,
            created_at=made_at,
            updated_at=made_at,
        )


class BookmarkEdit(BaseModel):
    """A Bookmark's label and Note, as they now are; never its Locator, which stays fixed."""

    model_config = ConfigDict(extra="forbid")  # a Locator sent along is refused, not ignored

    label: Label | None = None  # None: "Page N"
    note: Note = ""

    def label_at(self, locator_value: str) -> str:
        """The label for a Bookmark at this (stored) page."""
        return label_or_page(self.label, int(locator_value))


def label_or_page(label: str | None, page: int) -> str:
    return label if label is not None else f"Page {page}"


def to_api(stored: StoredBookmark) -> dict:
    return {
        "bookmark_id": stored.bookmark_id,
        "format": stored.format,
        "locator": locator_to_api(stored.locator_type, stored.locator_value),
        "label": stored.label,
        "note": stored.note,
        "created_at": stored.created_at,
        "updated_at": stored.updated_at,
    }
