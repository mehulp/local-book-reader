"""The real server's life: it stops when the UI goes quiet or the launcher asks (in
Background Mode, only when asked), listens on localhost only, and its page keeps it alive,
copes with a missing Library drive, and says when it's in Background Mode."""

import json
import socket
import time
import urllib.error
import urllib.request

import pytest
from playwright.sync_api import Page, expect

from tests.conftest import FakeTimer

STOP_HEADERS = {"X-Local-Book-Reader": "launcher"}


def post(url: str, headers: dict | None = None) -> int:
    request = urllib.request.Request(url, method="POST", headers=headers or {})
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.status


def get_json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=5) as response:
        return json.load(response)


def is_up(base_url: str) -> bool:
    try:
        get_json(f"{base_url}/api/health")
        return True
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        return False


def wait_until_down(base_url: str, within: float = 5) -> None:
    deadline = time.monotonic() + within
    while is_up(base_url):
        if time.monotonic() > deadline:
            pytest.fail("The server is still up")
        time.sleep(0.1)


def test_a_minute_without_a_heartbeat_stops_the_server(library, serve):
    silence = FakeTimer()
    base_url = serve(heartbeat_clock=silence)

    silence.advance(61)

    wait_until_down(base_url)


def test_regular_heartbeats_keep_the_server_running(library, serve):
    silence = FakeTimer()
    base_url = serve(heartbeat_clock=silence)

    for _ in range(4):
        silence.advance(50)
        assert post(f"{base_url}/api/heartbeat") == 200
    time.sleep(2.5)  # the server has looked at the silence twice since

    assert is_up(base_url)


def test_asking_the_server_to_stop_stops_it_cleanly_and_keeps_what_was_saved(library, serve):
    library.pdf("Fiction/Kim.pdf", pages=5)
    base_url = serve()
    kim = get_json(f"{base_url}/api/books")["books"][0]
    position = {
        "format": "pdf",
        "locator": {"type": "page", "value": 4},
        "zoom": "page-width",
        "scroll_ratio": 0.5,
        "writer": "test",
        "sequence": 1,
    }
    request = urllib.request.Request(
        f"{base_url}{kim['position_url']}", method="PUT", data=json.dumps(position).encode()
    )
    urllib.request.urlopen(request, timeout=5).close()

    assert post(f"{base_url}/api/shutdown", STOP_HEADERS) == 202
    wait_until_down(base_url)

    again = serve()
    assert get_json(f"{again}{kim['position_url']}")["position"]["locator"]["value"] == 4


def test_the_server_listens_on_localhost_only(library, serve):
    port = int(serve().rsplit(":", 1)[1])
    other_address = non_loopback_address()
    if not other_address:
        pytest.skip("No network address but loopback to try reaching the server from")

    with pytest.raises(OSError):
        socket.create_connection((other_address, port), timeout=2).close()


def test_the_page_says_when_the_reader_has_stopped(page: Page, library, serve):
    base_url = serve()
    page.goto(base_url)
    assert post(f"{base_url}/api/shutdown", STOP_HEADERS) == 202
    wait_until_down(base_url)

    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")  # the window is shown again

    expect(page.get_by_role("alert").filter(has_text="The reader has stopped")).to_be_visible()
    expect(page.get_by_role("region", name="Shelf")).to_be_hidden()


def test_the_page_sends_a_heartbeat_about_every_15_seconds(page: Page, library, serve):
    beats = []
    page.route(
        "**/api/heartbeat",
        lambda route: (beats.append(time.monotonic()), route.continue_()),
    )

    page.goto(serve())
    deadline = time.monotonic() + 25
    while len(beats) < 2 and time.monotonic() < deadline:
        page.wait_for_timeout(250)

    assert len(beats) >= 2, "Fewer than two heartbeats in 25 s"
    assert 13 <= beats[1] - beats[0] <= 17


def non_loopback_address() -> str | None:
    """This machine's address on its network, if it has one (no packet is sent)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.connect(("192.0.2.1", 9))  # TEST-NET-1: never routed anywhere real
        except OSError:
            return None
        address = probe.getsockname()[0]
    return None if address.startswith("127.") else address


def test_in_background_mode_a_minute_without_a_heartbeat_leaves_the_server_running(library, serve):
    silence = FakeTimer()
    base_url = serve(heartbeat_clock=silence, background=True)

    silence.advance(61)
    time.sleep(2.5)  # the server would have looked at the silence twice

    assert is_up(base_url)


def test_settings_say_when_the_server_runs_in_background_mode(page: Page, library, serve):
    settings = page.get_by_role("dialog", name="Settings")
    note = settings.get_by_text("Running in Background Mode")
    page.goto(serve())
    page.get_by_role("button", name="Settings", exact=True).click()
    expect(settings).to_contain_text(f"In use: {library.root}")  # the settings have loaded
    expect(note).to_be_hidden()

    page.goto(serve(background=True))
    page.get_by_role("button", name="Settings", exact=True).click()

    expect(note).to_be_visible()
    expect(note).to_contain_text("Stop Local Book Reader")
    expect(settings.get_by_role("button", name="Stop", exact=False)).to_have_count(0)  # no stop button (#45)
