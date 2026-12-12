"""What the launcher and the UI rely on to look after the server: who it is, whether the
Library drive is there, how it's asked to stop, and Background Mode (ADR 0007)."""

import time

from fastapi.testclient import TestClient

from reader import __version__
from reader.app import create_app
from tests.conftest import LOCAL, FakeTimer, scan_finished

STOP = {"X-Local-Book-Reader": "launcher"}


def test_health_names_the_app_and_its_version(library, start_app):
    response = start_app().get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "app": "local-book-reader",
        "name": "Local Book Reader",
        "version": __version__,
        "background": False,
    }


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
    assert client.get("/api/health", headers={"host": "127.0.0.1:47231"}).status_code == 200
    # Its own names at another port are another program, and so is no port at all (80).
    for host in ["127.0.0.1:1", "localhost:47232", "127.0.0.1", "localhost", "me@127.0.0.1:47231", ""]:
        assert client.get("/api/health", headers={"host": host}).status_code == 400, host
    # A page elsewhere whose name now points at 127.0.0.1 (DNS rebinding):
    assert client.get("/api/books", headers={"host": "attacker.example:47231"}).status_code == 400
    assert client.post("/api/shutdown", headers={"host": "attacker.example", **STOP}).status_code == 400


def test_only_the_readers_own_pages_may_change_anything(library, config, start_app):
    client = start_app()

    assert client.post("/api/heartbeat", headers={"origin": "https://attacker.example"}).status_code == 403
    assert client.post("/api/shutdown", headers={"origin": "https://attacker.example", **STOP}).status_code == 403
    assert client.post("/api/heartbeat", headers={"origin": "null"}).status_code == 403
    assert client.post("/api/heartbeat", headers={"origin": f"http://127.0.0.1:{config.port}"}).status_code == 200
    assert client.post("/api/heartbeat", headers={"origin": f"http://localhost:{config.port}"}).status_code == 200
    # The reader's window is always at its port; the same name at another is another site.
    assert client.post("/api/heartbeat", headers={"origin": "http://127.0.0.1"}).status_code == 403
    assert client.post("/api/heartbeat", headers={"origin": f"http://127.0.0.1:{config.port + 1}"}).status_code == 403
    assert client.get("/api/health", headers={"origin": "https://attacker.example"}).status_code == 200


def test_an_app_can_be_started_again_once_stopped(library, config):
    library.pdf("Fiction/Kim.pdf")
    app = create_app(config, stop=lambda: None)

    for _ in range(2):
        with TestClient(app, base_url=LOCAL) as client:
            scan_finished(client)
            assert [book["title"] for book in client.get("/api/books").json()["books"]] == ["Kim"]
            assert client.post("/api/heartbeat").json() == {"library_available": True}


class Stops:
    """Stands in for the server's way of stopping itself; counts the times it was asked."""

    def __init__(self) -> None:
        self.asked = 0

    def __call__(self) -> None:
        self.asked += 1


def after_the_watch_has_looked() -> None:
    time.sleep(2.5)  # it looks at the silence about once a second


def test_outside_background_mode_a_minute_of_silence_stops_the_server(library, start_app):
    stops, silence = Stops(), FakeTimer()
    start_app(stop=stops, heartbeat_clock=silence)

    silence.advance(61)
    after_the_watch_has_looked()

    assert stops.asked == 1


def test_in_background_mode_no_silence_stops_the_server(library, start_app):
    stops, silence = Stops(), FakeTimer()
    client = start_app(stop=stops, heartbeat_clock=silence, background=True)

    assert client.get("/api/health").json()["background"] is True
    assert client.get("/api/settings").json()["background"] is True
    silence.advance(60 * 60 * 24)
    after_the_watch_has_looked()
    assert stops.asked == 0
    assert client.post("/api/shutdown", headers=STOP).status_code == 202  # still stops when asked
    assert stops.asked == 1


def test_switching_to_background_mode_needs_the_launchers_header(library, start_app):
    client = start_app()

    assert client.post("/api/background").status_code == 403
    assert client.post("/api/background", headers={"origin": "https://attacker.example", **STOP}).status_code == 403
    assert client.get("/api/health").json()["background"] is False


def test_a_server_switched_to_background_mode_stops_watching_for_heartbeats(library, start_app):
    stops, silence = Stops(), FakeTimer()
    client = start_app(stop=stops, heartbeat_clock=silence)
    assert client.get("/api/settings").json()["background"] is False

    assert client.post("/api/background", headers=STOP).json() == {"background": True}

    assert client.get("/api/health").json()["background"] is True
    assert client.get("/api/settings").json()["background"] is True
    silence.advance(61)
    after_the_watch_has_looked()
    assert stops.asked == 0
    assert client.post("/api/background", headers=STOP).status_code == 200  # once more changes nothing
