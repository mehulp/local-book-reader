"""The Reader Tabs as the API sees them: the open Books in order, and the active one."""

from typing import Annotated, Self

from pydantic import BaseModel, Field, model_validator

from reader.store import ReaderTabs

MAX_TABS = 200  # far more than anyone keeps open; bounds the request


class TabSet(BaseModel):
    book_ids: Annotated[list[str], Field(max_length=MAX_TABS)]
    active: str | None  # None: the Shelf is showing
    writer: Annotated[str, Field(min_length=1, max_length=64)]  # one page load of the reader
    sequence: Annotated[int, Field(strict=True, ge=0)]  # orders that writer's saves

    @model_validator(mode="after")
    def one_tab_per_book_and_active_among_them(self) -> Self:
        if len(set(self.book_ids)) != len(self.book_ids):
            raise ValueError("a Book is open in at most one Reader Tab")
        if self.active is not None and self.active not in self.book_ids:
            raise ValueError("the active Book must be one of the open ones")
        return self

    def to_stored(self) -> ReaderTabs:
        return ReaderTabs(tuple(self.book_ids), self.active)


def to_api(tabs: ReaderTabs) -> dict:
    return {"book_ids": list(tabs.book_ids), "active": tabs.active}
