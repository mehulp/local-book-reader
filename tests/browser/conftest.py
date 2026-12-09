import json
import socket
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator

import pytest
import uvicorn

from reader.app import WEB, create_app
from reader.config import Config


@pytest.fixture
def serve(config: Config) -> Iterator[Callable[[], str]]:
    """Run the real server against the sample Library and return its base URL.
    Build the Library first: a scan starts when the server starts, and by default this
    waits for it to finish."""
    if not (WEB / "pdfjs" / "web" / "viewer.html").is_file():
        pytest.fail("PDF.js is missing: run `python scripts/fetch_pdfjs.py` first.")
    running: list[tuple[uvicorn.Server, threading.Thread]] = []

    def start(clock=None, wait_for_scan: bool = True) -> str:
        port = _free_port()
        app = create_app(config, clock=clock) if clock else create_app(config)
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while not server.started:
            if time.monotonic() > deadline or not thread.is_alive():
                pytest.fail("Server didn't start")
            time.sleep(0.05)
        running.append((server, thread))
        base_url = f"http://127.0.0.1:{port}"
        if wait_for_scan:
            _wait_for_scan(base_url)
        return base_url

    yield start
    for server, thread in running:
        server.should_exit = True
        thread.join(timeout=5)


def _wait_for_scan(base_url: str) -> None:
    deadline = time.monotonic() + 15
    while True:
        with urllib.request.urlopen(f"{base_url}/api/scan-status") as response:
            if not json.load(response)["running"]:
                return
        if time.monotonic() > deadline:
            pytest.fail("The scan didn't finish")
        time.sleep(0.02)


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
