"""Reading Positions as the API sees them, and as the Reader State stores them (ADR 0005).

Stored as `format` + `locator_type` + `locator_value`, never as a page column. The reader
is PDF-only, so every Locator is a page in practice, but the typed schema stays (ADR 0005). The zoom is the viewer's
named mode or an explicit percentage, never the scale it computed for one window size.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from reader.store import StoredPosition

# A Book is started once a save is past its first page, or arrives this long after its
# tab was opened: reading a long first page counts, a glance doesn't.
STARTED_AFTER = timedelta(seconds=60)

ZoomMode = Literal["page-width", "page-fit", "page-actual", "auto"]
ZOOM_MODES: tuple[str, ...] = ZoomMode.__args__
Percentage = Annotated[float, Field(strict=True, ge=10, le=2500)]  # PDF.js MIN_SCALE..MAX_SCALE


class PageLocator(BaseModel):
    type: Literal["page"]
    value: Annotated[int, Field(strict=True, ge=1)]


class PdfPosition(BaseModel):
    """What the reader saves: where in a PDF, at what zoom, how far down the page."""

    format: Literal["pdf"]
    locator: PageLocator
    zoom: ZoomMode | Percentage
    scroll_ratio: Annotated[float, Field(ge=0, le=1)]  # offset from the page's top / its height
    writer: Annotated[str, Field(min_length=1, max_length=64)]  # one page load of the reader
    sequence: Annotated[int, Field(strict=True, ge=0)]  # orders that writer's saves
    # False for the save a viewer sends after a minute open without moving: it marks the
    # Book started, and leaves the place another device has saved since (#61).
    moved: Annotated[bool, Field(strict=True)] = True

    def to_stored(self, now: datetime, tab_joined_at: datetime | None) -> StoredPosition:
        """`tab_joined_at`: when the Book's Reader Tab was opened, if it is open."""
        past_first_page = self.locator.value > 1
        read_for_a_while = tab_joined_at is not None and now - tab_joined_at >= STARTED_AFTER
        return StoredPosition(
            format=self.format,
            locator_type=self.locator.type,
            locator_value=str(self.locator.value),
            zoom=self.zoom if isinstance(self.zoom, str) else repr(float(self.zoom)),
            scroll_ratio=self.scroll_ratio,
            last_read_at=timestamp(now),
            writer=self.writer,
            sequence=self.sequence,
            started=past_first_page or read_for_a_while,
        )


def timestamp(moment: datetime) -> str:
    """How the Reader State writes a time: ISO 8601 UTC, one format, so it sorts as text."""
    return moment.astimezone(UTC).isoformat(timespec="milliseconds")


def locator_to_api(locator_type: str, locator_value: str) -> dict:
    """A stored Locator as the API gives it: a page is a number; any other Locator type
    would stay text (ADR 0005)."""
    return {"type": locator_type, "value": int(locator_value) if locator_type == "page" else locator_value}


def to_api(stored: StoredPosition) -> dict:
    return {
        "format": stored.format,
        "locator": locator_to_api(stored.locator_type, stored.locator_value),
        "zoom": stored.zoom if stored.zoom in ZOOM_MODES else float(stored.zoom),
        "scroll_ratio": stored.scroll_ratio,
        "last_read_at": stored.last_read_at,
        # Who saved it: a viewer catches up only on another page load's save (#61).
        "writer": stored.writer,
        "sequence": stored.sequence,
    }
