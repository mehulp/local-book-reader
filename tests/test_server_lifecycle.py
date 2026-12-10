"""What the launcher and the UI rely on to look after the server: who it is, whether the
Library drive is there, and how it's asked to stop."""

from fastapi.testclient import TestClient

from reader import __version__
from reader.app import create_app
from tests.conftest import LOCAL, scan_finished

STOP = {"X-Local-Book-Reader": "launcher"}


def test_health_names_the_app_and_its_version(library, start_app):
    response = start_app().get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"app": "local-book-reader", "name": "Local Book Reader", "version": __version__}


def test_the_library_is_available_when_its_root_is_there(library, start_app):
    status = start_app().get("/api/library").json()

    assert status == {"available": True, "reason": None, "library_root": str(library.root)}


def test_asking_to_stop_needs_the_launchers_header(library, start_app):
    client = start_app()

    assert client.post("/api/shutdown").status_code == 403
    # In process there's no server to stop; the real one is tested with `serve`.
    assert client.post("/api/shutdown", headers=STOP).status_code == 503


def test_a_heartbeat_says_whether_the_library_is_there(library, start_app):
    response = start_app().post("/api/heartbeat")

    assert (response.status_code, response.json()) == (200, {"library_available": True})


def test_the_server_answers_only_to_its_local_names(library, start_app):
    client = start_app()

    assert client.get("/api/health", headers={"host": "localhost:47231"}).status_code == 200
    # A page elsewhere whose name now points at 127.0.0.1 (DNS rebinding):
    assert client.get("/api/books", headers={"host": "attacker.example:47231"}).status_code == 400
    assert client.post("/api/shutdown", headers={"host": "attacker.example", **STOP}).status_code == 400


def test_only_the_readers_own_pages_may_change_anything(library, start_app):
    client = start_app()

    assert client.post("/api/heartbeat", headers={"origin": "https://attacker.example"}).status_code == 403
    assert client.post("/api/shutdown", headers={"origin": "https://attacker.example", **STOP}).status_code == 403
    assert client.post("/api/heartbeat", headers={"origin": "null"}).status_code == 403
    assert client.post("/api/heartbeat", headers={"origin": "http://127.0.0.1"}).status_code == 200
    assert client.get("/api/health", headers={"origin": "https://attacker.example"}).status_code == 200


def test_an_app_can_be_started_again_once_stopped(library, config):
    library.pdf("Fiction/Kim.pdf")
    app = create_app(config, stop=lambda: None)

    for _ in range(2):
        with TestClient(app, base_url=LOCAL) as client:
            scan_finished(client)
            assert [book["title"] for book in client.get("/api/books").json()["books"]] == ["Kim"]
            assert client.post("/api/heartbeat").json() == {"library_available": True}
