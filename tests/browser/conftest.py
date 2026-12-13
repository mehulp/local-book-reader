import dataclasses
import json
import socket
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
import uvicorn
from playwright.sync_api import Browser, Page, Playwright

from reader.app import WEB
from reader.config import AllowedHost, Config
from reader.server import build_server
from tests.browser.reader_ui import PORTRAIT


@pytest.fixture
def serve(config: Config, config_file: Path, no_dictionary: Path) -> Iterator[Callable[..., str]]:
    """Run the real server (as `python -m reader` does, on a free port) against the sample
    Library, as if from `config_file`, and return its base URL.
    Build the Library first: a scan starts when the server starts, and by default this
    waits for it to finish."""
    if not (WEB / "pdfjs" / "web" / "viewer.html").is_file():
        pytest.fail("PDF.js is missing: run `python scripts/fetch_pdfjs.py` first.")
    running: list[tuple[uvicorn.Server, threading.Thread]] = []

    def start(
        clock=None,
        heartbeat_clock=None,
        wait_for_scan: bool = True,
        folder_picker=None,
        background: bool = False,
        allowed_hosts: tuple[str, ...] = (),
        dictionary: Path | None = None,
    ) -> str:
        port = _free_port()
        server_config = dataclasses.replace(
            config, port=port, allowed_hosts=tuple(map(AllowedHost.parse, allowed_hosts))
        )
        clocks = {"clock": clock, "heartbeat_clock": heartbeat_clock}
        server = build_server(
            server_config,
            log_level="warning",
            config_path=config_file,
            folder_picker=folder_picker,
            background=background,
            dictionary_path=dictionary or no_dictionary,
            **{k: v for k, v in clocks.items() if v},
        )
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


@pytest.fixture
def ipad(browser: Browser, playwright: Playwright) -> Iterator[Callable[..., Page]]:
    """A page as on an iPad: its screen size, touch, and no hover."""
    device = {key: value for key, value in playwright.devices["iPad (gen 7)"].items() if key != "default_browser_type"}
    contexts = []

    def open_page(viewport: dict = PORTRAIT) -> Page:
        context = browser.new_context(**{**device, "viewport": viewport, "screen": viewport})
        contexts.append(context)
        return context.new_page()

    yield open_page
    for context in contexts:
        context.close()
