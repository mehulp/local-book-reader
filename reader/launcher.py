"""The launcher: what the Start-menu shortcut runs (ADR 0003).

1. Read the config.
2. Ask the fixed port who's there (/api/health):
   - our server: bring its window forward and stop there. Launching Edge again with the
     same profile would only open a second window. (If its window has gone, open one.)
   - something else: say so, and stop.
   - something that doesn't answer: wait a while for it (our server may be busy, or the
     machine just woke), and say so if it never does.
   - nothing: start the server without a console window, and wait until it answers.
3. Open the reader in an Edge app window with its own profile. Wait for the window to
   appear, then for it to go: Edge's process says little, as it may hand the window to
   another of its processes and exit at once, or stay running after it closes.
4. Ask the server to stop. (Its heartbeat watch is the backstop.)

Everything Windows-specific (processes, windows, message boxes, finding Edge) goes
through a `Platform`, so these decisions can be tested anywhere with a fake one. The
launcher runs without a console, so anything that goes wrong is shown in a message box,
and written to launcher.log next to the config.
"""

import argparse
import json
import socket
import sys
import time
import traceback
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from reader.config import Config, default_config_path, load_config
from reader.identity import APP_ID, APP_NAME, SHUTDOWN_HEADER

OURS, FOREIGN, BUSY, NOTHING = "ours", "foreign", "busy", "nothing"


@dataclass(frozen=True)
class Patience:
    """How long to wait for things, in seconds."""

    answer: float = 3.0  # for one answer from the port
    busy: float = 30.0  # for a port that takes connections but doesn't answer
    start: float = 60.0  # for the server to answer once started (a drive may be asleep)
    window: float = 60.0  # for Edge's window to appear
    look_every: float = 1.0  # between looks for the window


class Background(Protocol):
    def poll(self) -> int | None: ...


class Platform(Protocol):
    def start_backend(self, command: list[str], log_file: Path) -> Background:
        """Start the server with no console window, its output going to `log_file`."""

    def find_edge(self) -> Path | None: ...

    def start_edge(self, command: list[str]) -> None:
        """Start Edge, without waiting for it."""

    def window_exists(self, is_ours: Callable[[str], bool]) -> bool:
        """Whether there's an Edge window whose title `is_ours`."""

    def bring_forward(self, is_ours: Callable[[str], bool]) -> bool:
        """Bring such a window to the front; whether there was one."""

    def show_error(self, message: str) -> None: ...


def is_reader_title(title: str) -> bool:
    """The reader's window: titled with the app's name, after the open Book's title if
    one is open ("Kim · Local Book Reader")."""
    return title == APP_NAME or title.endswith(f" · {APP_NAME}")


def main() -> None:
    from reader.windows import WindowsPlatform  # only on Windows

    parser = argparse.ArgumentParser(prog="python -m reader.launcher")
    parser.add_argument("--config", type=Path, default=None, help="the settings file (config.toml)")
    sys.exit(launch(WindowsPlatform(), parser.parse_args().config))


def launch(
    platform: Platform,
    config_path: Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
    patience: Patience = Patience(),
) -> int:
    config_path = config_path or default_config_path()
    try:
        try:
            config = load_config(config_path)
        except Exception as error:  # missing, not TOML, or values of the wrong kind
            platform.show_error(f"Couldn't read the reader's settings in {config_path}:\n\n{error}")
            return 1
        return run(config, config_path, platform, sleep, patience)
    except Exception as error:
        # No console to show it on: say what happened, and keep the details.
        log_file = config_path.parent / "launcher.log"
        try:
            log_file.write_text(traceback.format_exc(), encoding="utf-8")
        except OSError:
            pass
        platform.show_error(f"The reader couldn't start:\n\n{error}\n\nDetails are in {log_file}.")
        return 1


def run(
    config: Config,
    config_path: Path,
    platform: Platform,
    sleep: Callable[[float], None] = time.sleep,
    patience: Patience = Patience(),
) -> int:
    home = config_path.parent
    base_url = f"http://127.0.0.1:{config.port}"
    who = probe(base_url, patience.answer)
    deadline = time.monotonic() + patience.busy
    while who == BUSY and time.monotonic() < deadline:
        sleep(patience.look_every)
        who = probe(base_url, patience.answer)
    if who == BUSY:
        platform.show_error(
            f"Something on port {config.port} is taking connections but not answering. "
            "If the reader is open, give it a moment, then try again."
        )
        return 1
    if who == FOREIGN:
        platform.show_error(
            f"Another program is using port {config.port}, which the reader needs.\n\n"
            f"Close that program, or choose another port in {config_path}."
        )
        return 1
    if who == OURS and platform.bring_forward(is_reader_title):
        return 0  # already open: one window is enough
    if who == NOTHING:
        log_file = home / "server.log"
        command = [str(backend_python()), "-m", "reader", "--config", str(config_path)]
        server = platform.start_backend(command, log_file)
        if not wait_until_ours(base_url, server, sleep, patience):
            platform.show_error(f"The reader's server didn't start. What it said is in {log_file}.")
            return 1

    edge = platform.find_edge()
    if edge is None:
        platform.show_error("Microsoft Edge wasn't found. The reader opens in an Edge window, so it needs Edge.")
        stop_server(base_url)
        return 1
    platform.start_edge(edge_command(edge, base_url, home))
    if not wait_for(lambda: platform.window_exists(is_reader_title), patience.window, sleep, patience):
        platform.show_error("The reader's window didn't open.")
        stop_server(base_url)
        return 1
    while platform.window_exists(is_reader_title):
        sleep(patience.look_every)
    stop_server(base_url)
    return 0


def edge_command(edge: Path, base_url: str, home: Path) -> list[str]:
    return [
        str(edge),
        f"--app={base_url}/",
        f"--user-data-dir={home / 'edge-profile'}",  # its own, so this window is its own process
        "--no-first-run",
        "--no-default-browser-check",
    ]


def probe(base_url: str, within: float = 3.0) -> str:
    """Who answers on the port: our server, something else, something that takes the
    connection but doesn't answer in time, or nothing at all."""
    try:
        with urllib.request.urlopen(f"{base_url}/api/health", timeout=within) as response:
            health = json.load(response)
    except urllib.error.HTTPError:
        return FOREIGN  # something web-like, but not us
    except urllib.error.URLError as error:
        if isinstance(error.reason, ConnectionRefusedError):
            return NOTHING
        return BUSY if isinstance(error.reason, (TimeoutError, socket.timeout)) else FOREIGN
    except ConnectionRefusedError:
        return NOTHING
    except TimeoutError:
        return BUSY
    except (OSError, ValueError):
        return FOREIGN  # answers, but not with our health
    return OURS if isinstance(health, dict) and health.get("app") == APP_ID else FOREIGN


def wait_until_ours(base_url: str, server: Background, sleep: Callable[[float], None], patience: Patience) -> bool:
    deadline = time.monotonic() + patience.start
    while time.monotonic() < deadline:
        if probe(base_url, patience.answer) == OURS:
            return True
        if server.poll() is not None:
            return False  # it stopped: see its log
        sleep(0.2)
    return False


def wait_for(condition: Callable[[], bool], within: float, sleep: Callable[[float], None], patience: Patience) -> bool:
    deadline = time.monotonic() + within
    while not condition():
        if time.monotonic() > deadline:
            return False
        sleep(patience.look_every)
    return True


def stop_server(base_url: str) -> None:
    request = urllib.request.Request(f"{base_url}/api/shutdown", method="POST", headers={SHUTDOWN_HEADER: "launcher"})
    try:
        urllib.request.urlopen(request, timeout=5).close()
    except OSError:
        pass  # gone already; and if not, its heartbeat watch stops it within a minute


def backend_python() -> Path:
    """The console-less launcher runs on pythonw.exe; the server runs on its python.exe,
    in a process started without a console window, so its output can go to a log."""
    executable = Path(sys.executable)
    if executable.name.lower() == "pythonw.exe":
        return executable.with_name("python.exe")
    return executable


if __name__ == "__main__":
    main()
