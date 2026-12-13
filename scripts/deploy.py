"""Install the reader on this Windows machine, or upgrade it in place (ADR 0003).

Run it with Windows Python, from the repository wherever it lives:

    py \\\\wsl.localhost\\Ubuntu\\home\\<you>\\projects\\pdf-reader\\scripts\\deploy.py

It installs into %LOCALAPPDATA%\\LocalBookReader (or --home):
- app\\           the reader's code, replaced on every deploy, with its own Python
                 environment in app\\.venv. That's made once, with what the reader needs;
                 a later deploy fetches only what a new version needs that isn't there,
                 so it works offline when nothing new is needed.
- config.toml    made with the defaults if there isn't one; never overwritten
The PDF.js viewer and the Dictionary (built from the pinned Open English WordNet release,
ADR 0008) are fetched into the repository the first time, then copied in with the code; the
Dictionary is built again when the pinned edition changes.
and puts three shortcuts in the Start menu (or --shortcut-dir), which run the reader with
these settings: "Local Book Reader", and for Background Mode (ADR 0007) "Local Book Reader
(background)" and "Stop Local Book Reader". A trial install under another --home is a
separate reader, with its own settings, logs and Edge profile. With --start-at-logon, the
background shortcut also goes in the Startup folder (or --startup-dir), so the reader
starts in Background Mode when you log in; --no-start-at-logon takes it out again, and
deploying with neither leaves it as it is. A trial install under another --home never
touches the real Startup folder: with either flag, it needs its own --startup-dir. A reader that's running is
asked to stop first, so nothing is in use while it's replaced. The Reader State lives in
the Library, and is never touched; nor are Edge's profile or the logs, next to app\\.
"""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

SOURCE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SOURCE))  # reader.config and reader.identity need nothing installed

from reader.config import DEFAULT_EXCLUDED_FOLDERS, DEFAULT_PORT  # noqa: E402
from reader.identity import APP_ID, APP_NAME, READER_HEADER  # noqa: E402

DEFAULT_LIBRARY_ROOT = r"E:\Pdf books"
BUILD_TOOLS = "setuptools>=75"  # as pyproject.toml's [build-system] requires
STOP_WITHIN = 20  # seconds for a running reader to stop


class Tools(Protocol):
    def run(self, command: list[str]) -> None: ...

    def create_shortcut(self, shortcut: Path, target: Path, arguments: str, working_dir: Path) -> None: ...


BACKGROUND_SHORTCUT = f"{APP_NAME} (background).lnk"


def deploy(
    source: Path,
    home: Path,
    shortcut_dir: Path,
    tools: Tools,
    stop: Callable[[Path], None] | None = None,
    startup_dir: Path | None = None,
    start_at_logon: bool | None = None,
    build_dictionary: Callable[[Path], None] | None = None,
) -> None:
    """`stop` asks a running reader to stop, given the config's path: stop_running_reader
    unless a test says otherwise. `build_dictionary` builds the Dictionary at the path it's
    given, from the pinned WordNet release (ADR 0008), when there's none from that edition:
    scripts/fetch_wordnet.py unless a test says otherwise, which mustn't download it. `start_at_logon` puts the background shortcut in
    `startup_dir` (True), takes it out (False), or leaves it as it is (None). Without a
    `startup_dir` (a trial install that didn't name one), it must be None."""
    if start_at_logon is not None and startup_dir is None:
        flag = "--start-at-logon" if start_at_logon else "--no-start-at-logon"
        raise SystemExit(
            f"{flag} would change the real Startup folder, which a trial install under another "
            "--home leaves alone. Give --startup-dir too."
        )
    viewer = source / "reader" / "web" / "pdfjs" / "web" / "viewer.html"
    if not viewer.is_file():
        _run_script(source, "fetch_pdfjs", "Couldn't fetch PDF.js")
    wordnet = _load_script(source, "fetch_wordnet")
    dictionary = source / "reader" / "dictionary.sqlite"
    if wordnet.edition(dictionary) != wordnet.EDITION:  # missing, or from another edition
        if build_dictionary:
            build_dictionary(dictionary)
        else:
            _run_script(source, "fetch_wordnet", "Couldn't build the Dictionary", dictionary)

    home.mkdir(parents=True, exist_ok=True)
    (stop or stop_running_reader)(home / "config.toml")

    app = home / "app"
    app.mkdir(exist_ok=True)
    print(f"Copying the reader to {app}")
    if (app / "reader").exists():
        shutil.rmtree(app / "reader")  # so files removed from the code are gone here too
    shutil.copytree(source / "reader", app / "reader", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(source / "pyproject.toml", app / "pyproject.toml")

    venv = app / ".venv"
    python = venv / "Scripts" / "python.exe"
    if not python.is_file():
        print(f"Making a Python environment in {venv}")
        tools.run([sys.executable, "-m", "venv", str(venv)])
        tools.run([str(python), "-m", "pip", "install", "--quiet", BUILD_TOOLS])
    print("Installing the reader and what it needs")
    # Built with the environment's own build tools, so nothing is fetched to build it.
    tools.run([str(python), "-m", "pip", "install", "--quiet", "--no-build-isolation", "--editable", str(app)])

    config = home / "config.toml"
    if not config.exists():
        print(f"Writing the default settings to {config}")
        config.write_text(default_config(), encoding="utf-8")

    pythonw = venv / "Scripts" / "pythonw.exe"
    launcher = f'-m reader.launcher --config "{config}"'
    shortcut_dir.mkdir(parents=True, exist_ok=True)
    for name, arguments in [
        (f"{APP_NAME}.lnk", launcher),
        (BACKGROUND_SHORTCUT, f"{launcher} --background"),
        (f"Stop {APP_NAME}.lnk", f"{launcher} --stop"),
    ]:
        print(f"Adding {shortcut_dir / name}")
        tools.create_shortcut(shortcut_dir / name, pythonw, arguments, app)
    if start_at_logon:
        print(f"Starting the reader in the background at logon: adding {startup_dir / BACKGROUND_SHORTCUT}")
        startup_dir.mkdir(parents=True, exist_ok=True)
        tools.create_shortcut(startup_dir / BACKGROUND_SHORTCUT, pythonw, f"{launcher} --background", app)
    elif start_at_logon is False and (startup_dir / BACKGROUND_SHORTCUT).exists():
        print(f"No longer starting the reader at logon: removing {startup_dir / BACKGROUND_SHORTCUT}")
        (startup_dir / BACKGROUND_SHORTCUT).unlink()
    print("Done. Start the reader from the Start menu.")


def default_config() -> str:
    folders = ", ".join(json.dumps(folder) for folder in DEFAULT_EXCLUDED_FOLDERS)
    return (
        "# Local Book Reader's settings. Deploying again never overwrites this file.\n"
        f"library_root = '{DEFAULT_LIBRARY_ROOT}'\n"
        f"excluded_folders = [{folders}]\n"
        f"port = {DEFAULT_PORT}\n"
    )


def stop_running_reader(config: Path) -> None:
    port = DEFAULT_PORT
    if config.is_file():
        try:
            with config.open("rb") as handle:
                port = int(tomllib.load(handle).get("port", DEFAULT_PORT))
        except (OSError, tomllib.TOMLDecodeError, TypeError, ValueError) as error:
            raise SystemExit(f"Couldn't read {config}: {error}\nFix it, then deploy again.") from error
    base_url = f"http://127.0.0.1:{port}"
    if not _is_ours(base_url):
        return
    print("Asking the running reader to stop")
    request = urllib.request.Request(f"{base_url}/api/shutdown", method="POST", headers={READER_HEADER: "deploy"})
    try:
        urllib.request.urlopen(request, timeout=5).close()
    except OSError as error:
        raise SystemExit(f"Couldn't ask the running reader to stop ({error}). Close its window, then deploy again.")
    deadline = time.monotonic() + STOP_WITHIN
    while _is_ours(base_url):
        if time.monotonic() > deadline:
            raise SystemExit("The running reader didn't stop. Close its window, then deploy again.")
        time.sleep(0.25)


def _is_ours(base_url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{base_url}/api/health", timeout=3) as response:
            return json.load(response).get("app") == APP_ID
    except (OSError, ValueError, AttributeError):
        return False


def _load_script(source: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, source / "scripts" / f"{name}.py")
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    return script


def _run_script(source: Path, name: str, failed: str, *arguments) -> None:
    if _load_script(source, name).main(*arguments) != 0:
        raise SystemExit(failed)


class WindowsTools:
    def run(self, command: list[str]) -> None:
        subprocess.run(command, check=True)

    def create_shortcut(self, shortcut: Path, target: Path, arguments: str, working_dir: Path) -> None:
        def quoted(text: object) -> str:
            return "'" + str(text).replace("'", "''") + "'"  # a PowerShell string literal

        script = (
            f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut({quoted(shortcut)}); "
            f"$s.TargetPath = {quoted(target)}; "
            f"$s.Arguments = {quoted(arguments)}; "
            f"$s.WorkingDirectory = {quoted(working_dir)}; "
            f"$s.Description = {quoted(APP_NAME)}; "
            "$s.Save()"
        )
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], check=True)


def main() -> None:
    if os.name != "nt":
        raise SystemExit("Deploy with Windows Python: the reader runs on Windows.")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    default_home = Path(os.environ["LOCALAPPDATA"]) / "LocalBookReader"
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    parser.add_argument("--home", type=Path, default=default_home)
    parser.add_argument("--shortcut-dir", type=Path, default=start_menu)
    parser.add_argument(
        "--startup-dir", type=Path, default=None, help="the Startup folder (by default the real one, for the real install)"
    )
    parser.add_argument(
        "--start-at-logon",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="start the reader in Background Mode when you log in (--no-start-at-logon to stop); "
        "left as it is if neither is given",
    )
    arguments = parser.parse_args()
    real_install = arguments.home.resolve() == default_home.resolve()
    deploy(
        SOURCE,
        arguments.home,
        arguments.shortcut_dir,
        WindowsTools(),
        startup_dir=arguments.startup_dir or (start_menu / "Startup" if real_install else None),
        start_at_logon=arguments.start_at_logon,
    )


if __name__ == "__main__":
    main()
