"""The deploy step, with its Windows tools (running commands, making shortcuts) faked:
what it installs where, what it leaves alone, that it stops a running reader, and the
Background Mode shortcuts, at logon if asked (ADR 0007).

Only the tests about stopping a reader ask a port whether a reader is on it, and only a
port they chose: never the default one, where a reader of the developer's may be running."""

import dataclasses
import http.server
import importlib.util
import json
import threading
import tomllib
from pathlib import Path

import pytest

from reader.config import load_config
from reader.identity import APP_ID
from reader.server import build_server
from tests.dictionary import SampleDictionary, Sense
from tests.test_launcher import _quiet, free_port, stops_soon, wait_until_listening

REPO = Path(__file__).resolve().parent.parent


def load_deploy():
    spec = importlib.util.spec_from_file_location("deploy", REPO / "scripts" / "deploy.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


deploy_script = load_deploy()
PINNED_EDITION = deploy_script._load_script(REPO, "fetch_wordnet").EDITION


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
        shortcut.write_text(arguments)  # a file there, as a real shortcut is


@pytest.fixture
def home(tmp_path) -> Path:
    return tmp_path / "AppData" / "Local" / "LocalBookReader"


@pytest.fixture
def start_menu(tmp_path) -> Path:
    return tmp_path / "Start Menu" / "Programs"


@pytest.fixture
def startup(start_menu) -> Path:
    return start_menu / "Startup"


def deploy(home, start_menu, tools=None, stop=None, source=REPO, build_dictionary=None, **logon):
    """Deploys with a stand-in for stopping a running reader, unless `stop` is given, and
    one for building the Dictionary, which never downloads WordNet."""
    tools = tools or FakeTools()
    deploy_script.deploy(
        source, home, start_menu, tools, stop or (lambda config: None),
        build_dictionary=build_dictionary or (lambda dictionary: None), **logon
    )
    return tools


@pytest.fixture
def source(tmp_path) -> Path:
    """A copy of the repository to deploy from, as it is before the Dictionary is built:
    the reader package's files linked from the real one, but no Dictionary among them."""
    copy = tmp_path / "pdf-reader"
    (copy / "reader").mkdir(parents=True)
    for child in (REPO / "reader").iterdir():
        if not child.name.startswith("dictionary.sqlite") and child.name != "__pycache__":
            (copy / "reader" / child.name).symlink_to(child)
    (copy / "scripts").symlink_to(REPO / "scripts")
    (copy / "pyproject.toml").symlink_to(REPO / "pyproject.toml")
    return copy


def deploy_stopping_the_reader(home, start_menu, tools=None):
    settings = tomllib.loads((home / "config.toml").read_text()) if (home / "config.toml").is_file() else {}
    assert settings.get("port", 47231) != 47231, "a test must not touch the default port"
    return deploy(home, start_menu, tools, stop=deploy_script.stop_running_reader)


def test_a_first_deploy_installs_the_app_its_environment_settings_and_shortcut(home, start_menu):
    asked_to_stop = []
    tools = deploy(home, start_menu, stop=asked_to_stop.append)

    assert asked_to_stop == [home / "config.toml"]

    app = home / "app"
    assert (app / "reader" / "app.py").is_file()
    assert (app / "reader" / "web" / "pdfjs" / "web" / "viewer.html").is_file()
    assert (app / "pyproject.toml").is_file()
    assert not list(app.rglob("__pycache__"))
    venv = app / ".venv"
    python = str(venv / "Scripts" / "python.exe")
    assert tools.commands == [
        [deploy_script.sys.executable, "-m", "venv", str(venv)],
        [python, "-m", "pip", "install", "--quiet", "setuptools>=75"],
        [python, "-m", "pip", "install", "--quiet", "--no-build-isolation", "--editable", str(app)],
    ]
    pythonw = venv / "Scripts" / "pythonw.exe"
    launcher = f'-m reader.launcher --config "{home / "config.toml"}"'
    assert tools.shortcuts == [
        (start_menu / "Local Book Reader.lnk", pythonw, launcher, app),
        (start_menu / "Local Book Reader (background).lnk", pythonw, f"{launcher} --background", app),
        (start_menu / "Stop Local Book Reader.lnk", pythonw, f"{launcher} --stop", app),
    ]


def test_a_first_deploy_builds_the_dictionary_and_installs_it_with_the_code(source, home, start_menu):
    built = []

    def build_dictionary(dictionary: Path) -> None:
        built.append(dictionary)
        dictionary.write_bytes(b"a Dictionary")

    deploy(home, start_menu, source=source, build_dictionary=build_dictionary)

    assert built == [source / "reader" / "dictionary.sqlite"]
    assert (home / "app" / "reader" / "dictionary.sqlite").read_bytes() == b"a Dictionary"


def built_from(edition: str, source: Path) -> bytes:
    """A Dictionary in the source, as built last time from that WordNet edition."""
    dictionary = SampleDictionary(source / "reader" / "dictionary.sqlite", edition=edition)
    dictionary.word("wolf", "noun", Sense("a wild dog"))
    return dictionary.path.read_bytes()


def test_a_dictionary_built_from_the_pinned_edition_is_installed_without_building_it_again(source, home, start_menu):
    built = built_from(PINNED_EDITION, source)

    def build_dictionary(dictionary: Path) -> None:
        raise AssertionError("built again")

    deploy(home, start_menu, source=source, build_dictionary=build_dictionary)

    assert (home / "app" / "reader" / "dictionary.sqlite").read_bytes() == built


def test_a_dictionary_from_another_edition_is_built_again(source, home, start_menu):
    built_from("2025", source)
    built = []

    deploy(home, start_menu, source=source, build_dictionary=built.append)

    assert built == [source / "reader" / "dictionary.sqlite"]


def test_the_build_tools_installed_are_the_ones_the_reader_is_built_with():
    with (REPO / "pyproject.toml").open("rb") as handle:
        assert tomllib.load(handle)["build-system"]["requires"] == [deploy_script.BUILD_TOOLS]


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
    # The environment is kept, and nothing is upgraded that the new version doesn't need,
    # so deploying again works offline.
    assert tools.commands == [
        [str(home / "app" / ".venv" / "Scripts" / "python.exe"),
         "-m", "pip", "install", "--quiet", "--no-build-isolation", "--editable", str(home / "app")]
    ]
    assert len(tools.shortcuts) == 3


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

    deploy_stopping_the_reader(home, start_menu)

    assert stops_soon(port)
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_a_reader_in_background_mode_is_stopped_too(library, config, home, start_menu):
    port = free_port()
    home.mkdir(parents=True)
    (home / "config.toml").write_text(f"library_root = '{library.root}'\nport = {port}\n")
    server = build_server(dataclasses.replace(config, port=port), log_level="warning", background=True)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_until_listening(port)

    deploy_stopping_the_reader(home, start_menu)

    assert stops_soon(port)
    thread.join(timeout=5)
    assert not thread.is_alive()


def test_start_at_logon_puts_the_background_shortcut_in_the_startup_folder(home, start_menu, startup):
    tools = deploy(home, start_menu, startup_dir=startup, start_at_logon=True)

    venv = home / "app" / ".venv"
    assert tools.shortcuts[-1] == (
        startup / "Local Book Reader (background).lnk",
        venv / "Scripts" / "pythonw.exe",
        f'-m reader.launcher --config "{home / "config.toml"}" --background',
        home / "app",
    )
    assert [path.name for path in startup.iterdir()] == ["Local Book Reader (background).lnk"]


def test_deploying_again_without_saying_keeps_starting_at_logon(home, start_menu, startup):
    deploy(home, start_menu, startup_dir=startup, start_at_logon=True)

    deploy(home, start_menu, startup_dir=startup)

    assert (startup / "Local Book Reader (background).lnk").is_file()


def test_no_start_at_logon_takes_the_background_shortcut_out_of_the_startup_folder(home, start_menu, startup):
    deploy(home, start_menu, startup_dir=startup, start_at_logon=True)
    (startup / "Someone else's.lnk").write_text("not ours")

    deploy(home, start_menu, startup_dir=startup, start_at_logon=False)

    assert [path.name for path in startup.iterdir()] == ["Someone else's.lnk"]
    assert (start_menu / "Local Book Reader (background).lnk").is_file()  # still in the Start menu


def test_without_start_at_logon_nothing_goes_in_the_startup_folder(home, start_menu, startup):
    deploy(home, start_menu, startup_dir=startup)
    deploy(home, start_menu, startup_dir=startup, start_at_logon=False)  # nothing there to take out

    assert not startup.exists()


@pytest.mark.parametrize("start_at_logon", [True, False])
def test_without_a_startup_folder_named_a_trial_install_refuses_the_logon_flags_before_installing(
    home, start_menu, start_at_logon
):
    tools = FakeTools()

    with pytest.raises(SystemExit) as stopped:
        deploy(home, start_menu, tools, startup_dir=None, start_at_logon=start_at_logon)

    assert "--startup-dir" in str(stopped.value)
    assert not (home / "app").exists()
    assert tools.commands == [] and tools.shortcuts == []


def test_without_a_startup_folder_named_a_trial_install_deploys_and_leaves_logon_alone(home, start_menu):
    tools = deploy(home, start_menu, startup_dir=None)

    assert [shortcut[0].parent for shortcut in tools.shortcuts] == [start_menu] * 3


def test_with_no_reader_running_the_deploy_goes_ahead(home, start_menu):
    home.mkdir(parents=True)
    (home / "config.toml").write_text(f"port = {free_port()}\n")

    deploy_stopping_the_reader(home, start_menu)

    assert (home / "app" / "reader" / "app.py").is_file()


@pytest.mark.parametrize(
    "settings",
    ["port = ", "port = 'forty'\n", "port = [47232]\n"],
    ids=["not TOML", "not a number", "not a single port"],
)
def test_settings_that_cannot_be_read_stop_the_deploy_before_anything_is_installed(home, start_menu, settings):
    home.mkdir(parents=True)
    (home / "config.toml").write_text(settings)
    tools = FakeTools()

    with pytest.raises(SystemExit) as stopped:
        deploy(home, start_menu, tools, stop=deploy_script.stop_running_reader)

    assert str(home / "config.toml") in str(stopped.value)
    assert not (home / "app").exists()
    assert tools.commands == [] and tools.shortcuts == []


def test_a_reader_that_refuses_to_stop_stops_the_deploy_before_anything_is_installed(home, start_menu):
    port = free_port()
    home.mkdir(parents=True)
    (home / "config.toml").write_text(f"port = {port}\n")
    tools = FakeTools()

    with refusing_reader(port), pytest.raises(SystemExit) as stopped:
        deploy_stopping_the_reader(home, start_menu, tools)

    assert "Close its window" in str(stopped.value)
    assert not (home / "app").exists()
    assert tools.commands == [] and tools.shortcuts == []


def test_the_default_settings_are_valid_toml():
    assert tomllib.loads(deploy_script.default_config())["library_root"] == r"E:\Pdf books"


class refusing_reader:
    """A reader, by its health check, that won't be asked to stop."""

    def __init__(self, port: int):
        handler = type(
            "Refusing", (http.server.BaseHTTPRequestHandler,),
            {"do_GET": _healthy, "do_POST": _forbidden, "log_message": _quiet},
        )
        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)

    def __enter__(self):
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_):
        self._server.shutdown()
        self._server.server_close()


def _healthy(handler) -> None:
    body = json.dumps({"app": APP_ID}).encode()
    handler.send_response(200)
    handler.send_header("Content-Type", "application/json")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _forbidden(handler) -> None:
    handler.send_response(403)
    handler.send_header("Content-Length", "0")
    handler.end_headers()
