"""Run the reader's server: `python -m reader [--config PATH] [--background]`.

Without --config, the settings are read from where `default_config_path` says. The
launcher always passes its own, so a trial install elsewhere never reads the real one.
With --background, it runs in Background Mode (ADR 0007): no heartbeat shutdown, so it
runs until it's asked to stop.
"""

import argparse
import logging
import sys
from pathlib import Path

from reader.config import default_config_path, load_config
from reader.server import build_server
from reader.settings import FolderPicker


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m reader", description="Run the reader's server.")
    parser.add_argument("--config", type=Path, help="the settings file (config.toml)")
    parser.add_argument("--background", action="store_true", help="keep running with no window (Background Mode)")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")  # as uvicorn's
    config_path = arguments.config or default_config_path()
    build_server(
        load_config(config_path),
        config_path=config_path,
        folder_picker=folder_picker(),
        background=arguments.background,
    ).run()


def folder_picker() -> FolderPicker | None:
    """Windows' own folder picker, in front of the reader's window; none elsewhere."""
    if sys.platform != "win32":
        return None
    from reader.launcher import is_reader_title
    from reader.windows import WindowsFolderPicker  # only on Windows

    return WindowsFolderPicker(is_reader_title)


if __name__ == "__main__":
    main()
