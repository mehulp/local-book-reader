"""Run the reader's server: `python -m reader`."""

import logging

from reader.config import load_config
from reader.server import build_server


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")  # as uvicorn's
    build_server(load_config()).run()


if __name__ == "__main__":
    main()
