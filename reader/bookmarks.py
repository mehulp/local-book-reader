"""Bookmarks as the API sees them (#38): a page in a Book, saved with a short label.

A Bookmark's Locator is typed, as a Reading Position's is (ADR 0005), and fixed once it
is made. Without a label, it is labelled by its page.
"""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from reader.positions import PageLocator, locator_to_api, timestamp
from reader.store import StoredBookmark

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class NewBookmark(BaseModel):
    format: Literal["pdf"]
    locator: PageLocator
    label: Label | None = None  # None: "Page N"

    def to_stored(self, now: datetime) -> StoredBookmark:
        """The Bookmark as the Reader State keeps it; the store gives it its id."""
        made_at = timestamp(now)
        return StoredBookmark(
            bookmark_id=None,
            format=self.format,
            locator_type=self.locator.type,
            locator_value=str(self.locator.value),
            label=self.label if self.label is not None else f"Page {self.locator.value}",
            created_at=made_at,
            updated_at=made_at,
        )


def to_api(stored: StoredBookmark) -> dict:
    return {
        "bookmark_id": stored.bookmark_id,
        "format": stored.format,
        "locator": locator_to_api(stored.locator_type, stored.locator_value),
        "label": stored.label,
        "created_at": stored.created_at,
        "updated_at": stored.updated_at,
    }
