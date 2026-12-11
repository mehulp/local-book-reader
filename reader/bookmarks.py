"""Bookmarks as the API sees them (#38, #39): a page in a Book, saved with a short label
and maybe a Note.

A Bookmark's Locator is typed, as a Reading Position's is (ADR 0005), and fixed once it
is made. Without a label, it is labelled by its page. A Note is plain text, kept as it
was written: no rich text or Markdown, and empty for none.
"""

import dataclasses
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from reader.positions import PageLocator, locator_to_api, timestamp
from reader.store import StoredBookmark

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
# Not trimmed: a Note's indentation and line breaks are the reader's. Only whitespace: none.
Note = Annotated[str, StringConstraints(max_length=20_000), AfterValidator(lambda note: note if note.strip() else "")]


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
    """A new label or Note for a Bookmark; what isn't sent stays as it was. Never its
    Locator, which stays fixed."""

    model_config = ConfigDict(extra="forbid")  # a Locator sent along is refused, not ignored

    label: Label | None = None  # null: "Page N"
    note: Note = ""

    def applied_to(self, stored: StoredBookmark, now: datetime) -> StoredBookmark:
        """The Bookmark after this edit; its last-changed time moves only if something did."""
        sent = self.model_fields_set
        label = label_or_page(self.label, stored.locator_value) if "label" in sent else stored.label
        note = self.note if "note" in sent else stored.note
        if (label, note) == (stored.label, stored.note):
            return stored
        return dataclasses.replace(stored, label=label, note=note, updated_at=timestamp(now))


def label_or_page(label: str | None, page: int | str) -> str:
    """A Bookmark left without a label is labelled by its page (its Locator's value)."""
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
