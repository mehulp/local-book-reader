"""Run the reader's server: `python -m reader`. Binds to localhost only (ADR 0003)."""

import logging

import uvicorn

from reader.app import create_app
from reader.config import load_config


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:     %(message)s")  # as uvicorn's
    config = load_config()
    uvicorn.run(create_app(config), host="127.0.0.1", port=config.port)


if __name__ == "__main__":
    main()
