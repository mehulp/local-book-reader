"""The Library Root setting (#27): checking a folder chosen for it, and saving it as
`library_root` in config.toml, changing nothing else in the file. The reader goes on with
the Library Root it started with; the saved one is used from the next start."""

import os
import re
import stat
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from reader.config import READER_STATE_FOLDER, load_config

# `library_root = '...'` or `= "..."`, before the first [table] (it's a top-level key).
LIBRARY_ROOT_LINE = re.compile(
    r"""^([ \t]*library_root[ \t]*=[ \t]*)('[^'\r\n]*'|"(?:[^"\\\r\n]|\\.)*")""", re.MULTILINE
)
FIRST_TABLE = re.compile(r"^[ \t]*\[", re.MULTILINE)


class FolderPicker(Protocol):
    def choose_folder(self) -> Path | None:
        """Ask for a folder with the system's own picker; None if cancelled."""


class SettingRefused(Exception):
    """Why a folder can't be saved as the Library Root; nothing was saved."""


@dataclass(frozen=True)
class Choice:
    """A folder chosen for the Library Root, as checked."""

    path: Path
    problem: str | None  # why it can't be saved
    warning: str | None  # what to know before saving it


def chosen_folder(text: str) -> Path | None:
    """The folder in a pasted path, without the spaces and quotes around it (Explorer's
    "Copy as path" adds quotes); None if there's no path there."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] == '"':
        text = text[1:-1].strip()
    return Path(text) if text else None


@dataclass(frozen=True)
class LibraryRootSetting:
    """`library_root` in the settings file the reader started from, whose Library Root
    is `in_use` until the reader is next started."""

    config_path: Path
    in_use: Path

    def saved(self) -> Path:
        """The Library Root the next start will open."""
        return load_config(self.config_path).library_root

    def check(self, text: str) -> Choice:
        path = chosen_folder(text)
        if path is None:
            return Choice(Path(), "Choose a folder.", None)
        return Choice(path, self._problem(path), _warning(path))

    def save(self, text: str) -> Path:
        """Save the folder in `text` as `library_root`, and return it. Raises
        SettingRefused if it can't be (the file is then as it was)."""
        choice = self.check(text)
        if choice.problem:
            raise SettingRefused(choice.problem)
        couldnt = f"Couldn't save the Library Root in {self.config_path}, so it's unchanged"
        try:
            before = self.config_path.read_bytes()
            _write(self.config_path, self._with_library_root(before.decode("utf-8"), choice.path).encode("utf-8"))
            if not self._reads_back(choice.path):
                _write(self.config_path, before)
                raise SettingRefused(f"{couldnt}.")
        except OSError as error:  # locked, say, or read-only
            raise SettingRefused(f"{couldnt}: {error.strerror or error}.") from error
        return choice.path

    def _problem(self, path: Path) -> str | None:
        if not path.is_absolute():
            return "Give the folder's whole path, as Explorer's address bar shows it."
        if not path.exists():
            return f"There's no folder at {path}."
        if not path.is_dir():
            return f"{path} is a file, not a folder."
        saved = self.saved()
        if path == saved == self.in_use:
            return f"{path} is already the Library Root in use."
        if path == saved:
            return f"{path} is already saved. Close and reopen Local Book Reader to open the Library there."
        return None  # (choosing the one in use again takes back a change waiting for a relaunch)

    def _reads_back(self, root: Path) -> bool:
        try:
            return self.saved() == root
        except Exception:  # no longer valid TOML, say
            return False

    def _with_library_root(self, text: str, root: Path) -> str:
        table = FIRST_TABLE.search(text)
        line = LIBRARY_ROOT_LINE.search(text, 0, table.start() if table else len(text))
        if line is None:
            raise SettingRefused(f"Couldn't find library_root in {self.config_path} to change it.")
        return text[: line.start(2)] + toml_string(str(root)) + text[line.end(2) :]


def _warning(path: Path) -> str | None:
    if path.is_dir() and not (path / READER_STATE_FOLDER).is_dir():
        return (
            "This folder has no Reader State yet. Reading Positions are kept in each Library Root's "
            "Reader State, so the reader will start with none here."
        )
    return None


def toml_string(text: str) -> str:
    """`text` as a TOML string: a literal string, as people write Windows paths
    ('E:\\Pdf books'), unless it can't be one."""
    if "'" not in text and not any(ord(c) < 0x20 and c != "\t" or ord(c) == 0x7F for c in text):
        return f"'{text}'"
    escaped = "".join(
        "\\\\" if c == "\\" else '\\"' if c == '"' else f"\\u{ord(c):04X}" if ord(c) < 0x20 or ord(c) == 0x7F else c
        for c in text
    )
    return f'"{escaped}"'


def _write(path: Path, content: bytes) -> None:
    """Replace the file's content all at once: it's never seen half-written. It keeps
    who may read it (a temporary file starts readable by its owner only)."""
    mode = stat.S_IMODE(path.stat().st_mode)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        os.chmod(temporary, mode)
        with os.fdopen(handle, "wb") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
