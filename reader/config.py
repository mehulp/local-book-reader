"""App config: where the Library is, which folders aren't part of it, the port, and the
extra names the reader answers to for Remote Access (`allowed_hosts`, ADR 0007).

The config file lives outside the Library, because it says where the Library is
(ADR 0002): `%LOCALAPPDATA%\\LocalBookReader\\config.toml` on Windows. The
LOCAL_BOOK_READER_CONFIG environment variable overrides the location.
"""

import os
import re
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
LOCAL_NAMES = ("127.0.0.1", "localhost")  # the reader's own names, always answered to
# An allowed host as the browser's address bar shows it: a name, and a port if not 443.
HOST_ENTRY = re.compile(r"(?P<name>[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)*)(?::(?P<port>\d{1,5}))?")


@dataclass(frozen=True)
class Config:
    library_root: Path
    excluded_folders: tuple[str, ...] = DEFAULT_EXCLUDED_FOLDERS
    port: int = DEFAULT_PORT
    allowed_hosts: tuple[str, ...] = ()  # as `allowed_host` gives them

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
        allowed_hosts=tuple(allowed_host(entry) for entry in _list_of(data.get("allowed_hosts", []))),
    )


def allowed_host(entry: object) -> str:
    """An `allowed_hosts` entry, lower-cased, as the browser's address bar shows the name
    `tailscale serve` answers on: `pc.tailnet.ts.net`, or `pc.tailnet.ts.net:8443` if it
    isn't on 443. Anything else is refused, saying why, so a mistake can't quietly let in
    more than was meant."""
    if not isinstance(entry, str):
        raise ValueError(f"allowed_hosts: {entry!r} isn't a host name in quotes, such as 'pc.tailnet.ts.net'")
    host = entry.strip().lower()
    example = "Give the name alone, as in 'pc.tailnet.ts.net'"
    if "://" in host:
        raise ValueError(f"allowed_hosts: {entry!r} has a scheme. {example}, without https://.")
    if "/" in host:
        raise ValueError(f"allowed_hosts: {entry!r} has a path. {example}, with nothing after it.")
    if "*" in host:
        raise ValueError(f"allowed_hosts: {entry!r} has a wildcard. List each name in full.")
    match = HOST_ENTRY.fullmatch(host)
    if not match or (match["port"] and not 0 < int(match["port"]) < 65536):
        raise ValueError(f"allowed_hosts: {entry!r} isn't a host name. {example}, with ':port' after it if needed.")
    if match["name"] in LOCAL_NAMES:
        raise ValueError(
            f"allowed_hosts: {entry!r} is one of the reader's own names, always answered to. "
            "Listing it would make the reader's own window look like another device."
        )
    return host


def _list_of(value: object) -> list:
    if not isinstance(value, list):
        raise ValueError(f"allowed_hosts must be a list, such as ['pc.tailnet.ts.net'], not {value!r}")
    return value
