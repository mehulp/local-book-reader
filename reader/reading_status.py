"""A Book's Reading Status: Finished if it carries a Finished mark, otherwise Reading once
it has been started (the flag behind Continue Reading), otherwise Not started. Only the
Finished mark is stored; the other two are worked out every time."""

from typing import Literal

NOT_STARTED, READING, FINISHED = "not_started", "reading", "finished"
ReadingStatus = Literal["not_started", "reading", "finished"]


def reading_status(finished: bool, started: bool) -> ReadingStatus:
    if finished:
        return FINISHED
    return READING if started else NOT_STARTED
