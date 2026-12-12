"""Remote Access in the real UI (#48, ADR 0007): the reader used from another device, at an
allowed host's HTTPS address through a stand-in for `tailscale serve`, works as it does in
its own window, except that the PC's folder picker isn't offered."""

import re

import pytest
from playwright.sync_api import BrowserType, Page, expect

from tests.browser.reader_ui import open_book, show_shelf
from tests.browser.tailscale_serve import TailscaleServe, make_certificate
from tests.browser.test_bookmarks import bookmark_rows, open_panel, panel
from tests.conftest import FakeFolderPicker

TAILNET = "pc.tailnet.ts.net"


@pytest.fixture(scope="session")
def certificate(tmp_path_factory):
    return make_certificate(tmp_path_factory.mktemp("serve"), TAILNET)


@pytest.fixture
def remote_page(browser_type: BrowserType, browser_type_launch_args: dict, certificate):
    """A page in a browser that finds the tailnet name at 127.0.0.1, as a device on the
    tailnet finds the PC, and takes Serve's certificate (here, a self-signed one)."""
    browser = browser_type.launch(
        **{**browser_type_launch_args, "args": [f"--host-resolver-rules=MAP {TAILNET} 127.0.0.1"]}
    )
    context = browser.new_context(ignore_https_errors=True)
    yield context.new_page()
    context.close()
    browser.close()


def test_the_reader_works_from_another_device_without_the_folder_picker(
    page: Page, remote_page: Page, library, serve, certificate
):
    library.pdf("Fiction/Kim.pdf", pages=5, text="Kim")
    with TailscaleServe(*certificate) as tailscale:
        base_url = serve(allowed_hosts=(f"{TAILNET}:{tailscale.port}",), folder_picker=FakeFolderPicker())
        tailscale.target_port = int(base_url.rsplit(":", 1)[1])
        remote_url = f"https://{TAILNET}:{tailscale.port}/"

        remote_page.goto(remote_url)
        assert remote_page.evaluate("location.origin") == remote_url.rstrip("/")
        open_book(remote_page, "Kim")
        open_panel(remote_page)
        panel(remote_page).get_by_role("button", name="Bookmark this page").click()
        panel(remote_page).get_by_role("textbox", name="Label").fill("The lama")
        panel(remote_page).get_by_role("button", name="Save").click()
        expect(bookmark_rows(remote_page)).to_have_text([re.compile(r"p\. 1\s*The lama")])

        show_shelf(remote_page)
        remote_page.get_by_role("button", name="Settings", exact=True).click()
        settings = remote_page.get_by_role("dialog", name="Settings")
        expect(settings).to_contain_text(f"In use: {library.root}")
        expect(settings.get_by_role("button", name="Browse…")).to_be_hidden()

        # The reader's own window, on the same server, still has it, and sees the Bookmark.
        page.goto(base_url)
        page.get_by_role("button", name="Settings", exact=True).click()
        expect(page.get_by_role("dialog", name="Settings").get_by_role("button", name="Browse…")).to_be_visible()
        page.get_by_role("dialog", name="Settings").get_by_role("button", name="Close").click()
        open_book(page, "Kim")
        open_panel(page)
        expect(bookmark_rows(page)).to_have_text([re.compile(r"p\. 1\s*The lama")])


def test_without_allowed_hosts_the_tailnet_address_is_refused(remote_page: Page, library, serve, certificate):
    library.pdf("Fiction/Kim.pdf")
    with TailscaleServe(*certificate) as tailscale:
        tailscale.target_port = int(serve().rsplit(":", 1)[1])

        response = remote_page.goto(f"https://{TAILNET}:{tailscale.port}/")

        assert response.status == 400
