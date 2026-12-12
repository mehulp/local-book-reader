"""Choosing the Library Root from Settings (#27): a folder pasted or picked is checked and
saved as `library_root` in config.toml, for the reader to use when it next starts."""

import os
from pathlib import Path

import pytest

from reader.config import load_config
from tests.library import SampleLibrary

OURS = {"X-Local-Book-Reader": "settings"}  # sent by the reader's own page

SETTINGS_FILE = """\
# Local Book Reader's settings
library_root = '{root}'   # where the Library is
excluded_folders = ["Misc - not books", "Magazines"]

port = 47231
"""


@pytest.fixture
def written_by_hand(config_file: Path, config) -> bytes:
    """A config.toml with comments, blank lines and Windows line endings, as a person
    edits it."""
    content = as_written_by_hand(config.library_root)
    config_file.write_bytes(content)
    return content


def as_written_by_hand(root: Path) -> bytes:
    return SETTINGS_FILE.format(root=root).replace("\n", "\r\n").encode()


def settings(client) -> dict:
    return client.get("/api/settings").json()


def save(client, path: str):
    return client.post("/api/settings/library-root", json={"path": path}, headers=OURS)


def check(client, path: str) -> dict:
    return client.get("/api/settings/library-root/check", params={"path": path}).json()


def test_settings_show_the_library_root_in_use(start_app, config):
    assert settings(start_app()) == {
        "library_root": str(config.library_root),
        "saved_library_root": None,
        "can_browse": False,
        "background": False,
    }


@pytest.mark.parametrize("pasted", ["{root}", '"{root}"', '  "{root}"\n'])
def test_a_pasted_folder_is_saved_and_nothing_else_in_the_file_changes(
    start_app, config_file, written_by_hand, other_library, pasted
):
    client = start_app()

    response = save(client, pasted.format(root=other_library.root))

    assert response.status_code == 200
    assert config_file.read_bytes() == as_written_by_hand(other_library.root)
    assert load_config(config_file).library_root == other_library.root


@pytest.mark.parametrize(
    "where, says",
    [
        (lambda tmp: tmp / "G drive" / "Pdf books", "There's no folder at"),
        (lambda tmp: SampleLibrary(tmp / "F drive").pdf("Kim.pdf"), "is a file, not a folder"),
        (lambda tmp: Path("Pdf books"), "whole path"),
        (lambda tmp: "  ", "Choose a folder"),
    ],
)
def test_what_isnt_a_folder_is_refused_and_nothing_is_saved(start_app, config_file, written_by_hand, tmp_path, where, says):
    client = start_app()
    chosen = str(where(tmp_path))

    assert says in check(client, chosen)["problem"]
    response = save(client, chosen)

    assert response.status_code == 400
    assert says in response.json()["detail"]
    assert config_file.read_bytes() == written_by_hand


def test_the_library_root_in_use_isnt_saved_again(start_app, config, config_file, written_by_hand):
    client = start_app()

    assert "already the Library Root in use" in check(client, str(config.library_root))["problem"]
    assert save(client, str(config.library_root)).status_code == 400
    assert config_file.read_bytes() == written_by_hand


def test_a_folder_already_saved_for_the_next_start_isnt_saved_again(start_app, config_file, other_library):
    client = start_app()
    save(client, str(other_library.root))
    saved = config_file.read_bytes()

    problem = check(client, str(other_library.root))["problem"]
    response = save(client, str(other_library.root))

    assert "already saved" in problem and "Close and reopen Local Book Reader" in problem
    assert response.status_code == 400
    assert config_file.read_bytes() == saved


def test_a_folder_without_reader_data_gets_a_warning_but_can_still_be_saved(start_app, config_file, other_library):
    client = start_app()

    checked = check(client, str(other_library.root))

    assert checked["problem"] is None
    assert "Reading Positions" in checked["warning"]
    assert save(client, str(other_library.root)).status_code == 200
    assert load_config(config_file).library_root == other_library.root


def test_a_library_the_reader_has_used_gets_no_warning(start_app, config_file, other_library, config):
    client = start_app()  # the reader opens the Library it starts with: it has Reader State now
    save(client, str(other_library.root))

    assert check(client, str(config.library_root)) == {
        "path": str(config.library_root),
        "problem": None,
        "warning": None,
    }


def test_the_running_reader_keeps_its_library_and_the_next_start_uses_the_saved_one(
    start_app, config, other_library, config_file
):
    client = start_app()
    saved = save(client, str(other_library.root)).json()

    assert saved == settings(client) == {
        "library_root": str(config.library_root),
        "saved_library_root": str(other_library.root),
        "can_browse": False,
        "background": False,
    }
    assert client.get("/api/library").json()["library_root"] == str(config.library_root)
    assert load_config(config_file).library_root == other_library.root  # what the next start reads


def test_choosing_the_library_in_use_again_takes_back_the_change_waiting_for_a_relaunch(
    start_app, config, other_library, config_file, written_by_hand
):
    client = start_app()
    save(client, str(other_library.root))

    assert save(client, str(config.library_root)).status_code == 200

    assert settings(client)["saved_library_root"] is None
    assert config_file.read_bytes() == written_by_hand


def test_a_path_with_a_quote_and_a_backslash_in_it_is_saved_so_it_reads_back(start_app, tmp_path, config_file):
    awkward = SampleLibrary(tmp_path / "Sam's \\ books").root

    assert save(start_app(), str(awkward)).status_code == 200
    assert load_config(config_file).library_root == awkward


def test_the_settings_file_keeps_who_may_read_it(start_app, config_file, other_library):
    config_file.chmod(0o640)

    save(start_app(), str(other_library.root))

    assert config_file.stat().st_mode & 0o777 == 0o640


@pytest.mark.skipif(os.name != "posix" or os.geteuid() == 0, reason="needs file permissions that bind")
def test_a_settings_file_that_cant_be_replaced_is_refused_with_a_message(
    start_app, config_file, written_by_hand, other_library
):
    client = start_app()
    config_file.parent.chmod(0o500)  # as when the folder or the file is locked
    try:
        response = save(client, str(other_library.root))
    finally:
        config_file.parent.chmod(0o700)

    assert response.status_code == 400
    assert "Couldn't save the Library Root" in response.json()["detail"]
    assert config_file.read_bytes() == written_by_hand


def test_settings_cant_be_changed_without_the_readers_header(start_app, folder_picker, other_library, config_file, written_by_hand):
    client = start_app(folder_picker=folder_picker)

    saving = client.post("/api/settings/library-root", json={"path": str(other_library.root)})
    browsing = client.post("/api/settings/browse")

    assert (saving.status_code, browsing.status_code) == (403, 403)
    assert config_file.read_bytes() == written_by_hand
    assert folder_picker.opened == 0


def test_browse_answers_with_the_folder_picked(start_app, folder_picker, other_library):
    client = start_app(folder_picker=folder_picker)
    folder_picker.chosen = other_library.root

    assert settings(client)["can_browse"] is True
    assert client.post("/api/settings/browse", headers=OURS).json() == {"path": str(other_library.root)}


def test_browse_answers_with_nothing_when_cancelled(start_app, folder_picker, config_file, written_by_hand):
    client = start_app(folder_picker=folder_picker)

    assert client.post("/api/settings/browse", headers=OURS).json() == {"path": None}
    assert config_file.read_bytes() == written_by_hand


def test_without_a_folder_picker_browse_isnt_offered(start_app):
    client = start_app()

    assert settings(client)["can_browse"] is False
    assert client.post("/api/settings/browse", headers=OURS).status_code == 404
