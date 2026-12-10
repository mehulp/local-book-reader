"""Run the reader's server: `python -m reader [--config PATH]`.

Without --config, the settings are read from where `default_config_path` says. The
launcher always passes its own, so a trial install elsewhere never reads the real one.
"""

import argparse
import logging
from pathlib import Path

from reader.config import load_config
from reader.server import build_server


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m reader", description="Run the reader's server.")
    parser.add_argument("--config", type=Path, help="the settings file (config.toml)")
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")  # as uvicorn's
    build_server(load_config(arguments.config)).run()


if __name__ == "__main__":
    main()
