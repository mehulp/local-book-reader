"""Moving a Book's Book Files out of the Library, and back again (ADR 0006).

The one place where the reader changes anything under the Library Root outside its own
Reader State. A Book File is never deleted: it is renamed into `Deleted/` or
`Duplicates/`, directly under the Library Root, under its own file name, with " (1)",
" (2)" and so on added if that name is taken. Both ends of every move are checked to lie
strictly inside the Library Root, clear of the Reader State, and nothing is overwritten.
A move of several Book Files happens completely or not at all.

Each move is recorded in the Reader State, so Undo can put the Book Files back where they
were for as long as they are still where they were moved to. The Book itself is never
forgotten: moved out, it is a Missing Book with its Reading Position kept.
"""

import itertools
import os
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from reader.config import DELETED_FOLDER, DUPLICATES_FOLDER, MOVED_OUT_FOLDERS, READER_STATE_FOLDER, Config
from reader.scanner import category_of
from reader.scans import Scans
from reader.store import BookFileRecord, MovedFile, MoveRecord, ReaderStateStore, path_key

DELETED = DELETED_FOLDER
DUPLICATES = DUPLICATES_FOLDER


class MoveRefused(Exception):
    """Nothing was moved, for the reason given, in words for the reader."""


@dataclass(frozen=True)
class Move:
    source: str  # relative to the Library Root, with forward slashes
    target: str


def plan(config: Config, store: ReaderStateStore, book_id: str, folder: str) -> list[Move]:
    """Where each of the Book's Book Files would go, as things stand."""
    sources = store.rel_paths_of(book_id)
    if not sources:
        raise MoveRefused("That Book has no Book File in the Library.")
    taken: set[str] = set()
    moves = []
    for source in sources:
        target = _free_name(config.library_root, folder, PurePosixPath(source).name, taken)
        taken.add(path_key(target))
        moves.append(Move(source, target))
    return moves


def move_out(
    config: Config, store: ReaderStateStore, scans: Scans, book_id: str, folder: str, confirmed: list[str], now: str
) -> MoveRecord:
    """Move every Book File of the Book into `folder`, as planned, provided they are still
    the ones `confirmed`; record it, and take them off the Shelf."""
    with _no_scan(scans):
        moves = plan(config, store, book_id, folder)
        if sorted(map(path_key, confirmed)) != sorted(path_key(move.source) for move in moves):
            raise MoveRefused("This Book's files have changed since you asked. Have another look.")
        root = config.library_root
        for move in moves:
            _check_inside(root, move.source, outside_of=MOVED_OUT_FOLDERS)
            _check_inside(root, move.target, within=folder)
        made = _make_folder(root, folder)
        try:
            _rename_all([(root / move.source, root / move.target) for move in moves])
        except MoveRefused:
            if made:
                (root / folder).rmdir()  # as it was: no folder
            raise
        files = [MovedFile(move.source, move.target, *_size_and_mtime(root / move.target)) for move in moves]
        return store.record_move_out(book_id, folder, files, now)


def undoable(config: Config, store: ReaderStateStore) -> list[MoveRecord]:
    """Recorded moves whose Book Files are all still where they were moved to, newest
    first."""
    return [
        record
        for record in store.move_records()
        if all((config.library_root / file.target).is_file() for file in record.files)
    ]


def undo(config: Config, store: ReaderStateStore, scans: Scans, action_id: int) -> MoveRecord:
    """Move the Book Files back to where they came from, and put them on the Shelf again."""
    with _no_scan(scans):
        record = next((r for r in undoable(config, store) if r.action_id == action_id), None)
        if record is None:
            raise MoveRefused("That move can't be undone: its files are no longer where they were moved to.")
        root = config.library_root
        for file in record.files:
            _check_inside(root, file.target, within=record.folder)
            _check_inside(root, file.source, outside_of=MOVED_OUT_FOLDERS)
            if (root / file.source).exists():
                raise MoveRefused(f"Something is already at {file.source}, so nothing was moved back.")
        for file in record.files:
            (root / file.source).parent.mkdir(parents=True, exist_ok=True)
        _rename_all([(root / file.target, root / file.source) for file in record.files])
        back = [
            BookFileRecord(file.source, record.book_id, *_size_and_mtime(root / file.source), category_of(file.source))
            for file in record.files
        ]
        store.record_move_back(record.action_id, back)
        return record


@contextmanager
def _no_scan(scans: Scans) -> Iterator[None]:
    """No Scan may run while Book Files move: it could record a file where it was a
    moment ago."""
    with scans.paused() as paused:
        if not paused:
            raise MoveRefused("The Library is being scanned. Try again when the Scan has finished.")
        yield


def _free_name(root: Path, folder: str, name: str, taken: set[str]) -> str:
    stem, suffix = os.path.splitext(name)
    for number in itertools.count():
        candidate = f"{folder}/{stem}{f' ({number})' if number else ''}{suffix}"
        if path_key(candidate) not in taken and not os.path.lexists(root / candidate):
            return candidate
    raise AssertionError("unreachable")


def _check_inside(root: Path, rel_path: str, within: str | None = None, outside_of: tuple[str, ...] = ()) -> None:
    """Refuse a path that, with every link and junction followed, isn't strictly inside
    the Library Root, is in the Reader State, isn't in the folder `within` (if given), or
    is in one of the folders `outside_of`."""
    real_root = root.resolve()
    resolved = (root / rel_path).resolve()
    if resolved == real_root or not resolved.is_relative_to(real_root):
        raise MoveRefused(f"{rel_path} is not inside the Library, so nothing was moved.")
    top = path_key(resolved.relative_to(real_root).parts[0])
    if top == path_key(READER_STATE_FOLDER) or top in {path_key(folder) for folder in outside_of}:
        raise MoveRefused(f"{rel_path} can't be moved from there, so nothing was moved.")
    if within is not None and (top != path_key(within) or len(resolved.relative_to(real_root).parts) != 2):
        raise MoveRefused(f"{rel_path} is not in the {within} folder, so nothing was moved.")


def _make_folder(root: Path, folder: str) -> bool:
    """Make the folder if it isn't there; whether this made it."""
    try:
        (root / folder).mkdir()
        return True
    except FileExistsError:
        return False
    except OSError as error:
        raise MoveRefused(f"Couldn't make the {folder} folder: {_reason(error)}. Nothing was moved.") from error


def _rename_all(pairs: list[tuple[Path, Path]]) -> None:
    """Rename each (source, target), or, if any fails, put back those already done."""
    done: list[tuple[Path, Path]] = []
    for source, target in pairs:
        try:
            _rename_no_replace(source, target)
        except OSError as error:
            for moved_from, moved_to in reversed(done):
                _rename_no_replace(moved_to, moved_from)
            raise MoveRefused(f"Couldn't move {source.name}: {_reason(error)}. Nothing was moved.") from error
        done.append((source, target))


def _rename_no_replace(source: Path, target: Path) -> None:
    """A rename within one volume that fails if the target exists. Windows' rename
    already refuses; elsewhere (Linux, where the tests run) rename would silently replace
    it, so link, then unlink, instead."""
    if os.name == "nt":
        os.rename(source, target)
        return
    os.link(source, target)
    try:
        os.unlink(source)
    except OSError:
        os.unlink(target)
        raise


def _size_and_mtime(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def _reason(error: OSError) -> str:
    return error.strerror or str(error)
