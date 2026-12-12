"""Remote Access through `tailscale serve` (#48, ADR 0007): the names in `allowed_hosts` are
answered to, the reader's own pages (in its window, or behind an allowed host over HTTPS)
are the only ones that may change anything, and another device can do everything but open
the PC's folder picker. Serve's requests are played here by the Host and Origin they carry."""

import pytest

from reader.config import load_config

TAILNET = "pc.tailnet.ts.net"
OURS = {"X-Local-Book-Reader": "page"}  # sent by the reader's own page


def remote(**headers) -> dict:
    """A request from the iPad's page, through Serve, which passes the browser's Host on."""
    return {"host": TAILNET, "origin": f"https://{TAILNET}", **OURS, **headers}


def test_without_allowed_hosts_a_tailnet_name_is_refused_as_before(library, start_app):
    client = start_app()

    assert client.get("/api/books", headers={"host": TAILNET}).status_code == 400
    assert client.post("/api/heartbeat", headers={"host": "127.0.0.1", "origin": f"https://{TAILNET}"}).status_code == 403


def test_an_allowed_host_is_answered_and_its_https_pages_may_change_things(library, config, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app(allowed_hosts=(TAILNET,))

    assert client.get("/api/books", headers={"host": TAILNET}).json()["total"] == 1
    assert client.post("/api/heartbeat", headers=remote()).status_code == 200
    # The reader's own window still works alongside, and its Origin passes even behind the
    # tailnet name (if Serve rewrote the Host the other way round, as below).
    assert client.post("/api/heartbeat", headers={"origin": f"http://127.0.0.1:{config.port}"}).status_code == 200
    assert client.post("/api/heartbeat", headers=remote(origin=f"http://127.0.0.1:{config.port}")).status_code == 200


@pytest.mark.parametrize(
    "origin",
    [
        f"http://{TAILNET}",  # Serve only speaks HTTPS
        f"https://{TAILNET}:8443",  # not the port listed
        "https://evil.example",
        "https://evil.pc.tailnet.ts.net",
        f"https://{TAILNET}.evil.example",
        "http://127.0.0.1:1",  # the window's name, at another port
        "null",
    ],
)
def test_any_other_origin_is_refused(library, start_app, origin):
    client = start_app(allowed_hosts=(TAILNET,))

    assert client.post("/api/heartbeat", headers=remote(origin=origin)).status_code == 403


def test_an_allowed_host_on_another_port_is_answered_at_that_port_only(library, start_app):
    client = start_app(allowed_hosts=(f"{TAILNET}:8443",))

    assert client.get("/api/health", headers={"host": f"{TAILNET}:8443"}).status_code == 200
    assert client.post("/api/heartbeat", headers=remote(origin=f"https://{TAILNET}:8443")).status_code == 200
    assert client.post("/api/heartbeat", headers=remote(origin=f"https://{TAILNET}")).status_code == 403


def test_if_serve_rewrites_the_host_the_origin_still_decides(library, config, start_app):
    client = start_app(allowed_hosts=(TAILNET,))
    rewritten = {"host": f"127.0.0.1:{config.port}", "x-forwarded-host": TAILNET}

    assert client.post("/api/heartbeat", headers={**rewritten, "origin": f"https://{TAILNET}"}).status_code == 200
    assert client.post("/api/heartbeat", headers={**rewritten, "origin": "https://evil.example"}).status_code == 403


def test_another_device_isnt_offered_the_folder_picker(library, start_app, folder_picker):
    client = start_app(allowed_hosts=(TAILNET,), folder_picker=folder_picker)

    assert client.get("/api/settings", headers={"host": TAILNET}).json()["can_browse"] is False
    assert client.get("/api/settings", headers={"x-forwarded-host": TAILNET}).json()["can_browse"] is False
    refused = client.post("/api/settings/browse", headers=remote())
    assert refused.status_code == 403
    assert "Paste the folder's path" in refused.json()["detail"]
    # Behind a rewritten Host with no X-Forwarded-Host, its Origin still gives it away.
    assert client.post("/api/settings/browse", headers={**OURS, "origin": f"https://{TAILNET}"}).status_code == 403
    assert folder_picker.opened == 0


def test_the_readers_own_window_still_has_the_folder_picker(library, start_app, folder_picker, other_library):
    folder_picker.chosen = other_library.root
    client = start_app(allowed_hosts=(TAILNET,), folder_picker=folder_picker)

    assert client.get("/api/settings").json()["can_browse"] is True
    assert client.post("/api/settings/browse", headers=OURS).json() == {"path": str(other_library.root)}
    assert folder_picker.opened == 1


def test_everything_else_works_from_another_device(library, start_app, config_file, other_library):
    library.pdf("Fiction/Kim.pdf", pages=5)
    client = start_app(allowed_hosts=(TAILNET,))
    kim = client.get("/api/books", headers={"host": TAILNET}).json()["books"][0]

    bookmark = {"format": "pdf", "locator": {"type": "page", "value": 3}, "label": "The lama"}
    made = client.post(f"/api/books/{kim['book_id']}/bookmarks", json=bookmark, headers=remote())
    assert made.status_code == 201
    finished = client.put(f"/api/books/{kim['book_id']}/finished", headers=remote())
    assert finished.status_code == 200
    saved = client.post("/api/settings/library-root", json={"path": str(other_library.root)}, headers=remote())
    assert saved.json()["saved_library_root"] == str(other_library.root)
    assert load_config(config_file).library_root == other_library.root


def test_allowed_hosts_are_read_from_the_settings_lower_cased(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("library_root = 'E:\\\\Pdf books'\nallowed_hosts = ['PC.Tailnet.ts.net', 'pc.tailnet.ts.net:8443']\n")

    assert load_config(path).allowed_hosts == ("pc.tailnet.ts.net", "pc.tailnet.ts.net:8443")


def test_without_allowed_hosts_there_are_none(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("library_root = 'E:\\\\Pdf books'\n")

    assert load_config(path).allowed_hosts == ()


@pytest.mark.parametrize(
    ("value", "says"),
    [
        ("['https://pc.tailnet.ts.net']", "has a scheme"),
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
def test_an_allowed_host_that_isnt_a_plain_name_is_refused_saying_why(tmp_path, value, says):
    path = tmp_path / "config.toml"
    path.write_text(f"library_root = 'E:\\\\Pdf books'\nallowed_hosts = {value}\n")

    with pytest.raises(ValueError, match="allowed_hosts") as refused:
        load_config(path)

    assert says in str(refused.value)
