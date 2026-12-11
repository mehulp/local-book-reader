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
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from reader.config import DELETED_FOLDER, DUPLICATES_FOLDER, MOVED_OUT_FOLDERS, READER_STATE_FOLDER, Config
from reader.scanner import category_of, in_read_folder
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
        except _StuckOut as stuck:
            # Some Book Files couldn't be put back: record those, so Undo can.
            left = [move for move in moves if root / move.target in stuck.targets]
            store.record_move_out(book_id, folder, [_moved(root, move) for move in left], now)
            names = ", ".join(move.source for move in left)
            raise MoveRefused(
                f"{stuck.reason} The reader couldn't put back {names}: Undo it from Moved Books."
            ) from None
        except MoveRefused:
            if made:
                _remove_empty([root / folder])  # as it was: no folder
            raise
        files = [_moved(root, move) for move in moves]
        try:
            return store.record_move_out(book_id, folder, files, now)
        except Exception:
            # Unrecorded, a move couldn't be undone from the reader: put it all back.
            _rename_all([(root / move.target, root / move.source) for move in reversed(moves)])
            raise


def undoable(config: Config, store: ReaderStateStore) -> list[MoveRecord]:
    """Recorded moves whose Book Files are all still where they were moved to, newest
    first. A file of the same name there now that isn't the one moved (another Book
    moved there after the first was emptied out) doesn't count: a rename keeps a file's
    size and time of last change, so both must be as they were."""
    return [record for record in store.move_records() if all(_still_there(config.library_root, f) for f in record.files)]


def _still_there(root: Path, file: MovedFile) -> bool:
    try:
        stat = (root / file.target).stat(follow_symlinks=False)
    except OSError:
        return False
    return (stat.st_size, stat.st_mtime_ns) == (file.size, file.mtime_ns)


def undo(config: Config, store: ReaderStateStore, scans: Scans, action_id: int, now: str) -> MoveRecord:
    """Move the Book Files back to where they came from, and put them on the Shelf again,
    seeded Finished if one is back in a Read Folder, as a Scan would (#37)."""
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
        made: list[Path] = []
        try:
            for file in record.files:
                made += _make_parents(root / file.source)
            _rename_all([(root / file.target, root / file.source) for file in record.files])
        except (MoveRefused, OSError) as error:
            _remove_empty(reversed(made))  # as they were: no new folders
            if isinstance(error, _StuckOut):
                raise MoveRefused(f"{error.reason} Some files may be half way back: check {record.folder}.") from None
            if isinstance(error, MoveRefused):
                raise
            raise MoveRefused(f"Couldn't make a folder to move back to: {_reason(error)}. Nothing was moved.") from error
        back = [
            BookFileRecord(file.source, record.book_id, *_size_and_mtime(root / file.source), category_of(file.source))
            for file in record.files
        ]
        in_read = {record.book_id} if any(in_read_folder(file.source) for file in record.files) else set()
        store.record_move_back(record.action_id, back, in_read, now)
        return record


_one_at_a_time = threading.Lock()


@contextmanager
def _no_scan(scans: Scans) -> Iterator[None]:
    """One move at a time, and no Scan while Book Files move: it could record a file where
    it was a moment ago."""
    with _one_at_a_time, scans.paused() as paused:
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


class _StuckOut(MoveRefused):
    """A rename failed, and so did putting back some of those already done: they are
    still at `targets`."""

    def __init__(self, reason: str, targets: set[Path]):
        super().__init__(reason)
        self.reason = reason
        self.targets = targets


def _rename_all(pairs: list[tuple[Path, Path]]) -> None:
    """Rename each (source, target), or, if any fails, put back those already done. Any
    that can't be put back are in the _StuckOut raised."""
    done: list[tuple[Path, Path]] = []
    for source, target in pairs:
        try:
            _rename_no_replace(source, target)
        except OSError as error:
            reason = f"Couldn't move {source.name}: {_reason(error)}."
            stuck = set()
            for moved_from, moved_to in reversed(done):
                try:
                    _rename_no_replace(moved_to, moved_from)
                except OSError:
                    stuck.add(moved_to)
            if stuck:
                raise _StuckOut(reason, stuck) from error
            raise MoveRefused(f"{reason} Nothing was moved.") from error
        done.append((source, target))


def _make_parents(path: Path) -> list[Path]:
    """Make the folders above `path` that aren't there, outermost first; those made."""
    missing = [parent for parent in reversed(path.parents) if not parent.exists()]
    for folder in missing:
        folder.mkdir()
    return missing


def _remove_empty(folders) -> None:
    for folder in folders:
        try:
            folder.rmdir()
        except OSError:
            pass  # not empty after all, or gone: leave it


def _moved(root: Path, move: Move) -> MovedFile:
    stat = (root / move.target).stat(follow_symlinks=False)
    return MovedFile(move.source, move.target, stat.st_size, stat.st_mtime_ns)


def _rename_no_replace(source: Path, target: Path) -> None:
    """A rename within one volume that fails if the target exists. Windows' rename
    already refuses; elsewhere (Linux, where the tests run) rename would silently replace
    it, so link, then unlink, instead."""
    if os.name == "nt":
        os.rename(source, target)
        return
    os.link(source, target, follow_symlinks=False)  # a link moves as the link, as a rename would
    try:
        os.unlink(source)
    except OSError:
        os.unlink(target)
        raise


def _size_and_mtime(path: Path) -> tuple[int, int]:
    """As the scanner records a Book File (reader.scanner)."""
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def _reason(error: OSError) -> str:
    return error.strerror or str(error)
