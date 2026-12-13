"""The reader's server: the app on uvicorn, bound to localhost only (ADR 0003), and able
to stop itself, when the launcher asks or the UI has gone quiet; in Background Mode
(ADR 0007), only when asked."""

import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import uvicorn

from reader.app import create_app, utc_now
from reader.config import Config
from reader.dictionary import DICTIONARY
from reader.settings import FolderPicker

HOST = "127.0.0.1"  # never reachable from another machine
STOP_WITHIN = 5  # seconds that requests still running get to finish when it stops


def build_server(
    config: Config,
    clock: Callable[[], datetime] = utc_now,
    heartbeat_clock: Callable[[], float] = time.monotonic,
    log_level: str = "info",
    config_path: Path | None = None,
    folder_picker: FolderPicker | None = None,
    background: bool = False,
    dictionary_path: Path = DICTIONARY,
) -> uvicorn.Server:
    def stop() -> None:
        server.should_exit = True  # uvicorn finishes what it's doing, then shuts down

    app = create_app(
        config,
        clock=clock,
        stop=stop,
        heartbeat_clock=heartbeat_clock,
        config_path=config_path,
        folder_picker=folder_picker,
        background=background,
        dictionary_path=dictionary_path,
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=HOST,
            port=config.port,
            log_level=log_level,
            # A request stuck on a slow or failing drive mustn't keep a stopped server up.
            timeout_graceful_shutdown=STOP_WITHIN,
        )
    )
    return server
