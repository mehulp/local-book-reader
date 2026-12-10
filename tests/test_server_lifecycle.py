"""What the launcher and the UI rely on to look after the server: who it is, whether the
Library drive is there, and how it's asked to stop."""

from reader import __version__


def test_health_names_the_app_and_its_version(library, start_app):
    response = start_app().get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"app": "local-book-reader", "name": "Local Book Reader", "version": __version__}


def test_the_library_is_available_when_its_root_is_there(library, start_app):
    status = start_app().get("/api/library").json()

    assert status == {"available": True, "library_root": str(library.root)}


def test_asking_to_stop_needs_the_launchers_header(library, start_app):
    client = start_app()

    assert client.post("/api/shutdown").status_code == 403  # e.g. from some web page
    # In process there's no server to stop; the real one is tested with `serve`.
    assert client.post("/api/shutdown", headers={"X-Local-Book-Reader": "launcher"}).status_code == 503


def test_a_heartbeat_is_accepted(library, start_app):
    assert start_app().post("/api/heartbeat").status_code == 204
