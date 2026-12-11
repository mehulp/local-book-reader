"""Bookmarks as the API sees them (#38): a page in a Book, saved with a short label.

A Bookmark's Locator is typed, as a Reading Position's is (ADR 0005), and fixed once it
is made. Without a label, it is labelled by its page.
"""

from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from reader.positions import PageLocator
from reader.store import StoredBookmark

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class NewBookmark(BaseModel):
    format: Literal["pdf"]
    locator: PageLocator
    label: Label | None = None  # None: "Page N"

    def label_or_page(self) -> str:
        return self.label if self.label is not None else f"Page {self.locator.value}"


def to_api(stored: StoredBookmark) -> dict:
    value = stored.locator_value
    return {
        "bookmark_id": stored.bookmark_id,
        "format": stored.format,
        "locator": {"type": stored.locator_type, "value": int(value) if stored.locator_type == "page" else value},
        "label": stored.label,
        "created_at": stored.created_at,
        "updated_at": stored.updated_at,
    }
