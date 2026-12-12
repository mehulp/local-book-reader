"""The launcher's decisions, with its Windows layer faked: the real server (in either
mode), a foreign process, one that doesn't answer, or nothing on the port, and the real
HTTP between them. Also its Background Mode shortcuts, --background and --stop (ADR 0007)."""

import dataclasses
import http.client
import http.server
import json
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from reader.launcher import BACKGROUND, STOP, Patience, is_reader_title, launch
from reader.server import build_server
from tests.conftest import FakeTimer

EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
REPO = Path(__file__).resolve().parent.parent
QUICK = Patience(answer=0.5, busy=1.0, start=10.0, window=1.0, look_every=0.01)


class FakeWindows:
    """Stands in for the Windows layer. Once Edge is started, the reader's window shows up
    after `window_appears_after` looks (titled with its address until then, as while it
    loads, or not there at all), and is closed after `window_closes_after` more. Edge's
    own process is never waited for."""

    def __init__(self, start_server=None, window_title: str | None = None, edge: Path | None = EDGE):
        self.start_server = start_server
        self.window_title = window_title  # the title of an Edge window open now, if any
        self.edge = edge
        self.window_appears_after = 0
        self.window_closes_after = 2
        self.calls: list[tuple] = []
        self.errors: list[str] = []
        self.infos: list[str] = []
        self._looks_since_edge: int | None = None

    def start_backend(self, command, log_file):
        self.calls.append(("start_backend", command, log_file))
        return self.start_server(command)

    def find_edge(self):
        return self.edge

    def start_edge(self, command):
        self.calls.append(("start_edge", command))
        self._looks_since_edge = 0

    def window_exists(self, is_ours):
        if self._looks_since_edge is not None:
            self._looks_since_edge += 1
            looks = self._looks_since_edge
            if looks <= self.window_appears_after:
                self.window_title = "127.0.0.1:47231/"  # still loading
            elif looks <= self.window_appears_after + self.window_closes_after:
                self.window_title = "Kim · Local Book Reader"  # with a Book open
            else:
                self.window_title = None  # the user closed it
        return self.window_title is not None and is_ours(self.window_title)

    def bring_forward(self, is_ours):
        self.calls.append(("bring_forward",))
        return self.window_title is not None and is_ours(self.window_title)

    def show_error(self, message):
        self.errors.append(message)

    def show_info(self, message):
        self.infos.append(message)

    def called(self, name: str) -> list[tuple]:
        return [call for call in self.calls if call[0] == name]


class Running:
    def __init__(self, server, thread):
        self.server, self.thread = server, thread

    def poll(self):
        return None if self.thread.is_alive() else 0


@pytest.fixture
def settings(library, tmp_path):
    """The launcher's config.toml, with a free port, next to where its logs and Edge's
    profile go."""
    home = tmp_path / "LocalBookReader"
    home.mkdir()
    path = home / "config.toml"
    path.write_text(f"library_root = '{library.root}'\nport = {free_port()}\n")
    return path


@pytest.fixture
def port(settings) -> int:
    from reader.config import load_config

    return load_config(settings).port


@pytest.fixture
def our_server(config, port):
    """Starts the real server on the configured port, as the launcher's backend would given
    `command` (in Background Mode if it says so)."""
    started: list[Running] = []

    def start(command=(), heartbeat_clock=None) -> Running:
        clock = {"heartbeat_clock": heartbeat_clock} if heartbeat_clock else {}
        server = build_server(
            dataclasses.replace(config, port=port),
            log_level="warning",
            background="--background" in command,
            **clock,
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        started.append(Running(server, thread))
        return started[-1]

    yield start
    for running in started:
        running.server.should_exit = True
        running.thread.join(timeout=5)


def run(windows, settings, **options) -> int:
    sleep = options.pop("sleep", lambda _: time.sleep(0.01))
    return launch(windows, settings, sleep=sleep, patience=QUICK, **options)


def test_with_nothing_running_it_starts_the_server_opens_edge_and_stops_the_server_after(
    settings, port, our_server
):
    windows = FakeWindows(start_server=our_server)

    assert run(windows, settings) == 0

    home = settings.parent
    [(_, command, log_file)] = windows.called("start_backend")
    assert command[1:] == ["-m", "reader", "--config", str(settings)]  # its settings, wherever they are
    assert log_file == home / "server.log"
    assert windows.called("start_edge") == [
        (
            "start_edge",
            [
                str(EDGE),
                f"--app=http://127.0.0.1:{port}/",
                f"--user-data-dir={home / 'edge-profile'}",
                "--no-first-run",
                "--no-default-browser-check",
            ],
        )
    ]
    assert stops_soon(port)
    assert windows.errors == []
    assert windows.infos == []


def test_with_our_server_running_it_brings_the_window_forward_and_does_nothing_else(settings, port, our_server):
    running = our_server()
    wait_until_listening(port)
    windows = FakeWindows(start_server=our_server, window_title="Kim · Local Book Reader")  # a Book is open

    assert run(windows, settings) == 0

    assert windows.called("bring_forward") == [("bring_forward",)]
    assert windows.called("start_edge") == []
    assert windows.called("start_backend") == []
    assert running.thread.is_alive()  # left running: its window is still open


def test_with_our_server_running_but_no_window_it_opens_one(settings, port, our_server):
    our_server()
    wait_until_listening(port)
    windows = FakeWindows(start_server=our_server, window_title="Local Book Reader Fan Club")  # not ours

    assert run(windows, settings) == 0

    assert windows.called("start_backend") == []  # the one there is used
    assert len(windows.called("start_edge")) == 1
    assert stops_soon(port)


@pytest.mark.parametrize(
    ("title", "ours"),
    [
        ("Local Book Reader", True),
        ("Kim · Local Book Reader", True),
        ("A Game of Thrones · Local Book Reader", True),
        ("127.0.0.1:47231/", False),
        ("Local Book Reader Fan Club", False),
        ("Local Book Reader - Notepad", False),
    ],
)
def test_the_readers_window_is_known_by_its_title(title, ours):
    assert is_reader_title(title) is ours


def test_a_window_slow_to_appear_is_waited_for_before_the_server_is_stopped(settings, port, our_server):
    windows = FakeWindows(start_server=our_server)
    windows.window_appears_after = 5  # Edge handed it on, and it's still loading
    up_meanwhile = []

    def sleep(_):
        up_meanwhile.append(is_listening(port))
        time.sleep(0.01)

    assert run(windows, settings, sleep=sleep) == 0

    assert up_meanwhile[-6:] == [True] * 6  # while it appeared, and while it was open
    assert stops_soon(port)


def test_a_window_that_never_appears_is_reported_and_the_server_stopped(settings, port, our_server):
    windows = FakeWindows(start_server=our_server)
    windows.window_appears_after = 10**6

    assert run(windows, settings) == 1

    assert "window didn't open" in windows.errors[0]
    assert stops_soon(port)


def test_a_foreign_process_on_the_port_is_reported_and_nothing_starts(settings, port):
    with foreign_server(port):
        windows = FakeWindows()

        assert run(windows, settings) == 1

    [message] = windows.errors
    assert f"port {port}" in message
    assert str(settings) in message
    assert windows.calls == []


def test_a_port_that_takes_connections_but_never_answers_is_not_called_another_program(settings, port):
    with socket.socket() as silent:  # e.g. our own server, stuck
        silent.bind(("127.0.0.1", port))
        silent.listen()
        windows = FakeWindows()

        assert run(windows, settings) == 1

    [message] = windows.errors
    assert "not answering" in message
    assert "Another program" not in message
    assert windows.calls == []


def test_a_server_that_fails_to_start_is_reported_with_its_log(settings):
    class Exited:
        def poll(self):
            return 1

    windows = FakeWindows(start_server=lambda command: Exited())

    assert run(windows, settings) == 1

    [message] = windows.errors
    assert str(settings.parent / "server.log") in message
    assert windows.called("start_edge") == []


def test_without_edge_it_says_so_and_stops_the_server(settings, port, our_server):
    windows = FakeWindows(start_server=our_server, edge=None)

    assert run(windows, settings) == 1

    assert "Edge" in windows.errors[0]
    assert stops_soon(port)


def test_settings_that_cannot_be_read_are_reported(tmp_path):
    windows = FakeWindows()

    assert run(windows, tmp_path / "config.toml") == 1

    assert str(tmp_path / "config.toml") in windows.errors[0]


def test_settings_of_the_wrong_kind_are_reported(settings):
    settings.write_text(settings.read_text() + "excluded_folders = 5\n")
    windows = FakeWindows()

    assert run(windows, settings) == 1

    assert str(settings) in windows.errors[0]


@pytest.mark.parametrize(
    ("value", "says"),
    [
        ("['https://pc.tailnet.ts.net']", "'https://pc.tailnet.ts.net' has a scheme"),
        ("['pc.tailnet.ts.net/reader']", "has a path"),
        ("['*.tailnet.ts.net']", "has a wildcard"),
        ("['pc tailnet']", "isn't a host name"),
        ("['pc.tailnet.ts.net:70000']", "isn't a host name"),
        ("['localhost']", "the reader's own names"),
        ("['127.0.0.1:47231']", "the reader's own names"),
        ("[47231]", "isn't a host name"),
        ("'pc.tailnet.ts.net'", "must be a list"),
    ],
)
def test_an_allowed_host_that_isnt_a_plain_name_is_reported_saying_why(settings, value, says):
    settings.write_text(settings.read_text() + f"allowed_hosts = {value}\n")
    windows = FakeWindows()

    assert run(windows, settings) == 1

    [message] = windows.errors
    assert str(settings) in message
    assert says in message
    assert windows.calls == []


def test_anything_unexpected_is_reported_and_its_details_kept(settings):
    def broken(command):
        raise OSError("python.exe is missing")

    windows = FakeWindows(start_server=broken)

    assert run(windows, settings) == 1

    [message] = windows.errors
    assert "python.exe is missing" in message
    log = settings.parent / "launcher.log"
    assert str(log) in message
    assert "Traceback" in log.read_text()


def test_the_background_shortcut_starts_the_server_in_background_mode_with_no_window(settings, port, our_server):
    windows = FakeWindows(start_server=our_server)

    assert run(windows, settings, mode=BACKGROUND) == 0

    [(_, command, log_file)] = windows.called("start_backend")
    assert command[1:] == ["-m", "reader", "--config", str(settings), "--background"]
    assert log_file == settings.parent / "server.log"
    assert windows.called("start_edge") == []
    assert health(port)["background"] is True
    [message] = windows.infos
    assert "running in the background" in message
    assert f"http://127.0.0.1:{port}/" in message
    assert "Stop Local Book Reader" in message
    assert windows.errors == []


def test_the_background_shortcut_switches_an_open_reader_to_background_mode(settings, port, our_server):
    running = our_server()
    wait_until_listening(port)
    windows = FakeWindows(start_server=our_server, window_title="Kim · Local Book Reader")

    assert run(windows, settings, mode=BACKGROUND) == 0

    assert windows.called("start_backend") == []  # no second server
    assert windows.called("start_edge") == []
    assert health(port)["background"] is True
    assert running.thread.is_alive()
    assert "running in the background" in windows.infos[0]


def test_the_background_shortcut_leaves_a_background_server_as_it_is(settings, port, our_server):
    our_server(["--background"])
    wait_until_listening(port)
    windows = FakeWindows(start_server=our_server)

    assert run(windows, settings, mode=BACKGROUND) == 0

    assert windows.calls == []
    assert "running in the background" in windows.infos[0]


def test_the_background_shortcut_reports_a_foreign_process_and_starts_nothing(settings, port):
    with foreign_server(port):
        windows = FakeWindows()

        assert run(windows, settings, mode=BACKGROUND) == 1

    assert f"port {port}" in windows.errors[0]
    assert windows.calls == [] and windows.infos == []


def test_the_stop_shortcut_stops_our_server_in_either_mode(settings, port, our_server):
    for command in ([], ["--background"]):
        our_server(command)
        wait_until_listening(port)
        windows = FakeWindows()

        assert run(windows, settings, mode=STOP) == 0

        assert not is_listening(port)  # waited for until gone
        assert windows.infos == ["Local Book Reader has stopped."]
        assert windows.errors == []


def test_the_stop_shortcut_with_nothing_running_says_so(settings):
    windows = FakeWindows()

    assert run(windows, settings, mode=STOP) == 0

    assert windows.infos == ["Local Book Reader isn't running."]
    assert windows.calls == []


def test_the_stop_shortcut_never_asks_another_program_to_stop(settings, port):
    with foreign_server(port) as foreign:
        windows = FakeWindows()

        assert run(windows, settings, mode=STOP) == 1

        assert foreign.posts == []
    assert f"port {port}" in windows.errors[0]
    assert windows.infos == []


def test_closing_the_window_leaves_a_background_server_running(settings, port, our_server):
    running = our_server(["--background"])
    wait_until_listening(port)
    windows = FakeWindows(start_server=our_server)  # no window open

    assert run(windows, settings) == 0

    assert len(windows.called("start_edge")) == 1
    assert windows.window_title is None  # the window was opened and closed
    assert running.thread.is_alive()
    assert is_listening(port)


def test_a_server_switched_to_background_mode_while_its_window_is_open_stays_running(settings, port, our_server):
    windows = FakeWindows(start_server=our_server)
    windows.window_closes_after = 10

    def sleep(_):
        if windows.window_title == "Kim · Local Book Reader" and not health(port)["background"]:
            assert run(FakeWindows(), settings, mode=BACKGROUND) == 0  # the background shortcut, meanwhile
        time.sleep(0.01)

    assert run(windows, settings, sleep=sleep) == 0

    assert windows.window_title is None
    assert health(port)["background"] is True
    assert is_listening(port)


def test_a_background_server_outlasts_the_heartbeat_limit_until_the_stop_shortcut(settings, port, our_server):
    silence = FakeTimer()
    our_server(["--background"], heartbeat_clock=silence)
    wait_until_listening(port)

    silence.advance(61)
    time.sleep(2.5)  # the watch would have looked twice

    assert health(port)["background"] is True
    assert run(FakeWindows(), settings, mode=STOP) == 0
    assert not is_listening(port)


@pytest.fixture
def real_backend():
    """A fake Windows layer whose backend is the real one: the command the launcher gives
    it, run as a process (`python -m reader --config ...`), reading the settings file."""
    windows = FakeWindows()
    processes: list[subprocess.Popen] = []

    def start_process(command, log_file):
        with log_file.open("wb") as log:
            processes.append(subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT, cwd=REPO))
        return processes[-1]

    windows.start_backend = start_process
    windows.processes = processes
    yield windows
    for process in processes:
        process.kill()


def test_the_background_shortcut_runs_the_real_server_in_background_mode_until_stopped(settings, port, real_backend):
    assert run(real_backend, settings, mode=BACKGROUND) == 0, (settings.parent / "server.log").read_text()

    assert health(port)["background"] is True
    assert run(FakeWindows(), settings, mode=STOP) == 0
    assert real_backend.processes[0].wait(timeout=10) == 0  # it shut down cleanly


def test_the_real_server_answers_the_allowed_hosts_in_its_settings(settings, port, real_backend):
    settings.write_text(settings.read_text() + "allowed_hosts = ['PC.Tailnet.ts.net:8443']\n")

    assert run(real_backend, settings, mode=BACKGROUND) == 0, (settings.parent / "server.log").read_text()

    assert status_for_host(port, "pc.tailnet.ts.net:8443") == 200  # read lower-cased, at its port
    assert status_for_host(port, "pc.tailnet.ts.net") == 400
    assert status_for_host(port, "elsewhere.tailnet.ts.net:8443") == 400
    assert run(FakeWindows(), settings, mode=STOP) == 0


def status_for_host(port: int, host: str) -> int:
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/api/health", headers={"Host": host})
        return connection.getresponse().status
    finally:
        connection.close()


@pytest.mark.parametrize("mode", [BACKGROUND, STOP])
def test_the_background_and_stop_shortcuts_wait_for_a_port_that_never_answers_then_say_so(settings, port, mode):
    with socket.socket() as silent:  # e.g. our own server, stuck
        silent.bind(("127.0.0.1", port))
        silent.listen()
        windows = FakeWindows()

        assert run(windows, settings, mode=mode) == 1

    [message] = windows.errors
    assert "not answering" in message
    assert windows.calls == [] and windows.infos == []


def health(port: int) -> dict:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as response:
        return json.load(response)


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
        self.posts: list[str] = []  # the paths it was sent a POST to
        posts = self.posts

        def do_post(handler) -> None:
            posts.append(handler.path)
            _hello(handler)

        handler = type(
            "Hello", (http.server.BaseHTTPRequestHandler,), {"do_GET": _hello, "do_POST": do_post, "log_message": _quiet}
        )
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
