"""App config: where the Library is, which folders aren't part of it, and the port.

The config file lives outside the Library, because it says where the Library is
(ADR 0002): `%LOCALAPPDATA%\\LocalBookReader\\config.toml` on Windows. The
LOCAL_BOOK_READER_CONFIG environment variable overrides the location.
"""

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

DEFAULT_PORT = 47231
DEFAULT_EXCLUDED_FOLDERS = ("Misc - not books",)
READER_STATE_FOLDER = ".reader_state"
# Where the reader moves Book Files out of the Library (ADR 0006): always Excluded
# Folders, whatever `excluded_folders` says, so a moved Book File never comes back.
DELETED_FOLDER = "Deleted"
DUPLICATES_FOLDER = "Duplicates"
MOVED_OUT_FOLDERS = (DELETED_FOLDER, DUPLICATES_FOLDER)


@dataclass(frozen=True)
class Config:
    library_root: Path
    excluded_folders: tuple[str, ...] = DEFAULT_EXCLUDED_FOLDERS
    port: int = DEFAULT_PORT

    @property
    def reader_state_dir(self) -> Path:
        return self.library_root / READER_STATE_FOLDER


def default_config_path() -> Path:
    if override := os.environ.get("LOCAL_BOOK_READER_CONFIG"):
        return Path(override)
    if local_app_data := os.environ.get("LOCALAPPDATA"):
        return Path(local_app_data) / "LocalBookReader" / "config.toml"
    return Path.home() / ".config" / "local-book-reader" / "config.toml"


def load_config(path: Path | None = None) -> Config:
    path = path or default_config_path()
    if not path.is_file():
        raise FileNotFoundError(
            f"No config at {path}. Create it with at least: library_root = 'E:\\\\Pdf books'"
        )
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    return Config(
        library_root=Path(data["library_root"]),
        excluded_folders=tuple(data.get("excluded_folders", DEFAULT_EXCLUDED_FOLDERS)),
        port=int(data.get("port", DEFAULT_PORT)),
    )
