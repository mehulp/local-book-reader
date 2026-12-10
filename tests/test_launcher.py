"""The launcher's decisions, with its Windows layer faked: the real server, a foreign
process or nothing on the port, and the real HTTP between them."""

import dataclasses
import http.server
import socket
import threading
import time
from pathlib import Path

import pytest

from reader.config import Config
from reader.launcher import launch, run
from reader.server import build_server

EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")


class FakeEdge:
    def __init__(self, on_close):
        self._on_close = on_close

    def wait(self) -> int:
        self._on_close()  # the user closes the window
        return 0


class FakeWindows:
    """Stands in for the Windows layer. Its window is open from Edge's launch until the
    Edge process ends (or for `window_lingers` more looks, as after a hand-off)."""

    def __init__(self, start_server, window_open: bool = False, edge: Path | None = EDGE):
        self.start_server = start_server
        self.window_open = window_open
        self.edge = edge
        self.window_lingers = 0
        self.calls: list[tuple] = []
        self.errors: list[str] = []

    def start_backend(self, command, log_file):
        self.calls.append(("start_backend", command, log_file))
        return self.start_server()

    def find_edge(self):
        return self.edge

    def start_edge(self, command):
        self.calls.append(("start_edge", command))
        self.window_open = True
        return FakeEdge(on_close=self._edge_ended)

    def _edge_ended(self):
        self.calls.append(("edge_ended",))

    def window_exists(self, title):
        assert title == "Local Book Reader"
        if self.window_lingers:
            self.window_lingers -= 1
            return True
        if ("edge_ended",) in self.calls:
            self.window_open = False
        return self.window_open

    def bring_forward(self, title):
        self.calls.append(("bring_forward", title))
        return self.window_open

    def show_error(self, message):
        self.errors.append(message)

    def called(self, name: str) -> list[tuple]:
        return [call for call in self.calls if call[0] == name]


class Running:
    def __init__(self, server, thread):
        self.server, self.thread = server, thread

    def poll(self):
        return None if self.thread.is_alive() else 0


@pytest.fixture
def port_config(config) -> Config:
    return dataclasses.replace(config, port=free_port())


@pytest.fixture
def our_server(port_config):
    """Starts the real server on the configured port, as the launcher's backend would."""
    started: list[Running] = []

    def start() -> Running:
        server = build_server(port_config, log_level="warning")
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        started.append(Running(server, thread))
        return started[-1]

    yield start
    for running in started:
        running.server.should_exit = True
        running.thread.join(timeout=5)


def test_with_nothing_running_it_starts_the_server_opens_edge_and_stops_the_server_after(
    library, port_config, our_server, tmp_path
):
    windows = FakeWindows(start_server=our_server)

    assert run(port_config, windows, home=tmp_path) == 0

    [(_, command, log_file)] = windows.called("start_backend")
    assert command[1:] == ["-m", "reader"]
    assert log_file == tmp_path / "server.log"
    assert windows.called("start_edge") == [
        (
            "start_edge",
            [
                str(EDGE),
                f"--app=http://127.0.0.1:{port_config.port}/",
                f"--user-data-dir={tmp_path / 'edge-profile'}",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        )
    ]
    assert stops_soon(port_config.port)
    assert windows.errors == []


def test_with_our_server_running_it_brings_the_window_forward_and_does_nothing_else(
    library, port_config, our_server, tmp_path
):
    running = our_server()
    wait_until_listening(port_config.port)
    windows = FakeWindows(start_server=our_server, window_open=True)

    assert run(port_config, windows, home=tmp_path) == 0

    assert windows.called("bring_forward") == [("bring_forward", "Local Book Reader")]
    assert windows.called("start_edge") == []
    assert windows.called("start_backend") == []
    assert running.thread.is_alive()  # left running: its window is still open


def test_with_our_server_running_but_no_window_it_opens_one(library, port_config, our_server, tmp_path):
    our_server()
    wait_until_listening(port_config.port)
    windows = FakeWindows(start_server=our_server, window_open=False)

    assert run(port_config, windows, home=tmp_path) == 0

    assert windows.called("start_backend") == []  # the one there is used
    assert len(windows.called("start_edge")) == 1
    assert stops_soon(port_config.port)


def test_a_foreign_process_on_the_port_is_reported_and_nothing_starts(port_config, our_server, tmp_path):
    with foreign_server(port_config.port):
        windows = FakeWindows(start_server=our_server)

        assert run(port_config, windows, home=tmp_path) == 1

    [message] = windows.errors
    assert f"port {port_config.port}" in message
    assert str(tmp_path / "config.toml") in message
    assert windows.calls == []


def test_a_server_that_fails_to_start_is_reported_with_its_log(port_config, tmp_path):
    class Exited:
        def poll(self):
            return 1

    windows = FakeWindows(start_server=Exited)

    assert run(port_config, windows, home=tmp_path, sleep=lambda _: None) == 1

    [message] = windows.errors
    assert str(tmp_path / "server.log") in message
    assert windows.called("start_edge") == []


def test_without_edge_it_says_so_and_stops_the_server(library, port_config, our_server, tmp_path):
    windows = FakeWindows(start_server=our_server, edge=None)

    assert run(port_config, windows, home=tmp_path) == 1

    assert "Edge" in windows.errors[0]
    assert stops_soon(port_config.port)


def test_the_server_is_stopped_only_once_the_window_has_gone(library, port_config, our_server, tmp_path):
    windows = FakeWindows(start_server=our_server)
    windows.window_lingers = 3  # Edge's process ended, but it handed the window on
    up_while_lingering = []

    def sleep(_):
        up_while_lingering.append(is_listening(port_config.port))

    assert run(port_config, windows, home=tmp_path, sleep=sleep) == 0

    assert up_while_lingering[-3:] == [True, True, True]
    assert stops_soon(port_config.port)


def test_settings_that_cannot_be_read_are_reported(tmp_path):
    windows = FakeWindows(start_server=None)

    assert launch(windows, config_path=tmp_path / "config.toml") == 1

    assert str(tmp_path / "config.toml") in windows.errors[0]


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def is_listening(port: int) -> bool:
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def wait_until_listening(port: int) -> None:
    deadline = time.monotonic() + 10
    while not is_listening(port):
        assert time.monotonic() < deadline, "The server didn't start"
        time.sleep(0.05)


def stops_soon(port: int) -> bool:
    deadline = time.monotonic() + 10
    while is_listening(port):
        if time.monotonic() > deadline:
            return False
        time.sleep(0.05)
    return True


class foreign_server:
    """Some other program's web server on the port."""

    def __init__(self, port: int):
        handler = type("Hello", (http.server.BaseHTTPRequestHandler,), {"do_GET": _hello, "log_message": _quiet})
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self._server.shutdown()
        self._server.server_close()


def _hello(handler) -> None:
    body = b"<html>Hello from some other program</html>"
    handler.send_response(200)
    handler.send_header("Content-Type", "text/html")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _quiet(*_) -> None:
    pass
