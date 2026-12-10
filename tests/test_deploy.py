"""The deploy step, with its Windows tools (running commands, making the shortcut) faked:
what it installs where, what it leaves alone, and that it stops a running reader."""

import dataclasses
import importlib.util
import threading
import tomllib
from pathlib import Path

import pytest

from reader.config import load_config
from reader.server import build_server
from tests.test_launcher import free_port, stops_soon, wait_until_listening

REPO = Path(__file__).resolve().parent.parent


def load_deploy():
    spec = importlib.util.spec_from_file_location("deploy", REPO / "scripts" / "deploy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deploy_script = load_deploy()


class FakeTools:
    def __init__(self):
        self.commands: list[list[str]] = []
        self.shortcuts: list[tuple] = []

    def run(self, command):
        self.commands.append(command)
        if command[1:3] == ["-m", "venv"]:  # as `python -m venv` would
            scripts = Path(command[3]) / "Scripts"
            scripts.mkdir(parents=True)
            (scripts / "python.exe").touch()
            (scripts / "pythonw.exe").touch()

    def create_shortcut(self, shortcut, target, arguments, working_dir):
        self.shortcuts.append((shortcut, target, arguments, working_dir))


@pytest.fixture
def home(tmp_path) -> Path:
    return tmp_path / "AppData" / "Local" / "LocalBookReader"


@pytest.fixture
def start_menu(tmp_path) -> Path:
    return tmp_path / "Start Menu" / "Programs"


def deploy(home, start_menu, tools=None):
    tools = tools or FakeTools()
    deploy_script.deploy(REPO, home, start_menu, tools)
    return tools


def test_a_first_deploy_installs_the_app_its_environment_settings_and_shortcut(home, start_menu):
    tools = deploy(home, start_menu)

    app = home / "app"
    assert (app / "reader" / "app.py").is_file()
    assert (app / "reader" / "web" / "pdfjs" / "web" / "viewer.html").is_file()
    assert (app / "pyproject.toml").is_file()
    assert not list(app.rglob("__pycache__"))
    venv = app / ".venv"
    assert tools.commands[0][1:] == ["-m", "venv", str(venv)]
    assert tools.commands[1] == [
        str(venv / "Scripts" / "python.exe"), "-m", "pip", "install", "--quiet", "--upgrade", "--editable", str(app)
    ]
    assert tools.shortcuts == [
        (start_menu / "Local Book Reader.lnk", venv / "Scripts" / "pythonw.exe", "-m reader.launcher", app)
    ]


def test_the_default_settings_point_at_the_library_drive(home, start_menu):
    deploy(home, start_menu)

    config = load_config(home / "config.toml")
    assert str(config.library_root) == r"E:\Pdf books"
    assert config.excluded_folders == ("Misc - not books",)
    assert config.port == 47231


def test_deploying_again_upgrades_in_place_and_keeps_the_settings(home, start_menu):
    deploy(home, start_menu)
    settings = "library_root = 'F:\\\\Books'\nport = 50000\n"
    (home / "config.toml").write_text(settings)
    (home / "app" / "reader" / "removed_since.py").write_text("# from an older version")
    (home / "edge-profile").mkdir()
    (home / "edge-profile" / "Preferences").write_text("{}")
    (home / "server.log").write_text("last run")

    tools = deploy(home, start_menu)

    assert (home / "config.toml").read_text() == settings
    assert not (home / "app" / "reader" / "removed_since.py").exists()
    assert (home / "edge-profile" / "Preferences").read_text() == "{}"
    assert (home / "server.log").read_text() == "last run"
    assert [command[1:3] for command in tools.commands] == [["-m", "pip"]]  # the environment is kept
    assert len(tools.shortcuts) == 1


def test_deploying_never_touches_the_reader_state(library, home, start_menu):
    library.pdf("Fiction/Kim.pdf")
    state = library.root / ".reader_state"
    state.mkdir()
    (state / "reader.db").write_bytes(b"the reader's memory")
    (home).mkdir(parents=True)
    (home / "config.toml").write_text(f"library_root = '{library.root}'\n")
    before = {path: path.read_bytes() for path in library.root.rglob("*") if path.is_file()}

    deploy(home, start_menu)

    assert {path: path.read_bytes() for path in library.root.rglob("*") if path.is_file()} == before


def test_a_running_reader_is_stopped_before_its_files_are_replaced(library, config, home, start_menu):
    port = free_port()
    home.mkdir(parents=True)
    (home / "config.toml").write_text(f"library_root = '{library.root}'\nport = {port}\n")
    server = build_server(dataclasses.replace(config, port=port), log_level="warning")
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_until_listening(port)

    deploy(home, start_menu)

    assert stops_soon(port)
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_the_default_settings_are_valid_toml():
    assert tomllib.loads(deploy_script.default_config())["library_root"] == r"E:\Pdf books"
