"""Reading Positions as the API sees them, and as the Reader State stores them (ADR 0005).

Stored as `format` + `locator_type` + `locator_value`, never as a page column, so EPUB
positions are a new row type later and not a schema change. The zoom is the viewer's
named mode or an explicit percentage, never the scale it computed for one window size.
"""

from datetime import UTC, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from reader.store import StoredPosition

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

    def to_stored(self, now: datetime | None = None) -> StoredPosition:
        return StoredPosition(
            format=self.format,
            locator_type=self.locator.type,
            locator_value=str(self.locator.value),
            zoom=self.zoom if isinstance(self.zoom, str) else repr(float(self.zoom)),
            scroll_ratio=self.scroll_ratio,
            last_read_at=(now or datetime.now(UTC)).isoformat(timespec="milliseconds"),
            writer=self.writer,
            sequence=self.sequence,
        )


def to_api(stored: StoredPosition) -> dict:
    value = stored.locator_value
    return {
        "format": stored.format,
        # A page is a number; other Locators (an EPUB CFI, later) stay text.
        "locator": {"type": stored.locator_type, "value": int(value) if stored.locator_type == "page" else value},
        "zoom": stored.zoom if stored.zoom in ZOOM_MODES else float(stored.zoom),
        "scroll_ratio": stored.scroll_ratio,
        "last_read_at": stored.last_read_at,
    }
