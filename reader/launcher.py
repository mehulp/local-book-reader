"""The launcher: what the Start-menu shortcut runs (ADR 0003).

1. Read the config.
2. Ask the fixed port who's there (/api/health):
   - our server: bring its window forward and stop there. Launching Edge again with the
     same profile would only open a second window. (If its window has gone, open one.)
   - something else: say so, and stop.
   - nothing: start the server without a console window, and wait until it answers.
3. Open the reader in an Edge app window with its own profile, and wait for it to close.
4. Ask the server to stop. (Its heartbeat watch is the backstop.)

Everything Windows-specific (processes, windows, message boxes, finding Edge) goes
through a `Platform`, so these decisions can be tested anywhere with a fake one.
"""

import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from reader.config import Config, default_config_path, load_config
from reader.identity import APP_ID, APP_NAME, SHUTDOWN_HEADER

WINDOW_TITLE = APP_NAME  # the page's <title>, which Edge gives its app window
START_WITHIN = 60.0  # seconds for the server to answer after starting (a drive may be asleep)
WINDOW_GONE_EVERY = 1.0  # seconds between looks for the window, once Edge's process has ended

OURS, FOREIGN, NOTHING = "ours", "foreign", "nothing"


class Background(Protocol):
    def poll(self) -> int | None: ...


class Foreground(Protocol):
    def wait(self) -> int: ...


class Platform(Protocol):
    def start_backend(self, command: list[str], log_file: Path) -> Background:
        """Start the server with no console window, its output going to `log_file`."""

    def find_edge(self) -> Path | None: ...

    def start_edge(self, command: list[str]) -> Foreground: ...

    def window_exists(self, title: str) -> bool: ...

    def bring_forward(self, title: str) -> bool:
        """Bring the window with this title to the front; whether there was one."""

    def show_error(self, message: str) -> None: ...


def main() -> None:
    from reader.windows import WindowsPlatform  # only on Windows

    sys.exit(launch(WindowsPlatform()))


def launch(platform: Platform, config_path: Path | None = None, sleep: Callable[[float], None] = time.sleep) -> int:
    config_path = config_path or default_config_path()
    try:
        config = load_config(config_path)
    except (OSError, ValueError, KeyError) as error:
        platform.show_error(f"Couldn't read the reader's settings in {config_path}:\n\n{error}")
        return 1
    return run(config, platform, home=config_path.parent, sleep=sleep)


def run(config: Config, platform: Platform, home: Path, sleep: Callable[[float], None] = time.sleep) -> int:
    base_url = f"http://127.0.0.1:{config.port}"
    who = probe(base_url)
    if who == FOREIGN:
        platform.show_error(
            f"Another program is using port {config.port}, which the reader needs.\n\n"
            f"Close that program, or choose another port in {home / 'config.toml'}."
        )
        return 1
    if who == OURS and platform.bring_forward(WINDOW_TITLE):
        return 0  # already open: one window is enough
    if who == NOTHING:
        log_file = home / "server.log"
        server = platform.start_backend([str(backend_python()), "-m", "reader"], log_file)
        if not wait_until_ours(base_url, server, sleep):
            platform.show_error(f"The reader's server didn't start. What it said is in {log_file}.")
            return 1

    edge = platform.find_edge()
    if edge is None:
        platform.show_error("Microsoft Edge wasn't found. The reader opens in an Edge window, so it needs Edge.")
        stop_server(base_url)
        return 1
    platform.start_edge(edge_command(edge, base_url, home)).wait()
    # Edge may have handed the window to another of its processes and exited at once: the
    # window being gone is what counts.
    while platform.window_exists(WINDOW_TITLE):
        sleep(WINDOW_GONE_EVERY)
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


def probe(base_url: str) -> str:
    """Who answers on the port: our server, something else, or nothing at all."""
    try:
        with urllib.request.urlopen(f"{base_url}/api/health", timeout=3) as response:
            health = json.load(response)
    except urllib.error.HTTPError:
        return FOREIGN  # something web-like, but not us
    except urllib.error.URLError as error:
        return NOTHING if isinstance(error.reason, ConnectionRefusedError) else FOREIGN
    except ConnectionRefusedError:
        return NOTHING
    except (OSError, ValueError):
        return FOREIGN  # answers, but not with our health
    return OURS if isinstance(health, dict) and health.get("app") == APP_ID else FOREIGN


def wait_until_ours(base_url: str, server: Background, sleep: Callable[[float], None]) -> bool:
    deadline = time.monotonic() + START_WITHIN
    while time.monotonic() < deadline:
        if probe(base_url) == OURS:
            return True
        if server.poll() is not None:
            return False  # it stopped: see its log
        sleep(0.2)
    return False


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
