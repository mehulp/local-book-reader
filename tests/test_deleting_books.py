"""Deleting a Book from the reader: its Book Files move to the Library Root's Deleted
folder, never anywhere else and never for good (ADR 0006)."""

import os

import pytest
from fastapi.testclient import TestClient

from reader.app import create_app
from reader.config import Config
from tests.conftest import LOCAL, rescan, scan_finished
from tests.test_continue_reading import Reader


def book_ids(client) -> dict[str, str]:
    return {book["title"]: book["book_id"] for book in client.get("/api/books").json()["books"]}


def planned(client, book_id: str) -> list[tuple[str, str]]:
    response = client.get(f"/api/books/{book_id}/deletion")
    assert response.status_code == 200, response.text
    return [(move["from"], move["to"]) for move in response.json()["moves"]]


def delete(client, book_id: str, sources: list[str] | None = None):
    """Delete as the page does: plan, then confirm with the Book Files the plan named."""
    if sources is None:
        sources = [source for source, _ in planned(client, book_id)]
    return client.post(f"/api/books/{book_id}/delete", json={"from": sources})


def test_deleting_a_book_moves_its_book_file_to_the_deleted_folder(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf")
    library.pdf("Fiction/Shogun.pdf")
    client = start_app()
    kim = book_ids(client)["Kim"]

    assert planned(client, kim) == [("Fiction/Kim - Rudyard Kipling.pdf", "Deleted/Kim - Rudyard Kipling.pdf")]
    response = delete(client, kim)

    assert response.status_code == 200, response.text
    assert not (library.root / "Fiction/Kim - Rudyard Kipling.pdf").exists()
    assert (library.root / "Deleted/Kim - Rudyard Kipling.pdf").is_file()
    assert list(book_ids(client)) == ["Shogun"]


def moved(client) -> list[dict]:
    response = client.get("/api/moves")
    assert response.status_code == 200
    return response.json()["moves"]


def undo(client, action_id: int):
    return client.post(f"/api/moves/{action_id}/undo")


def files_under(root) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*.pdf")
        if not path.relative_to(root).parts[0].startswith(".")
    )


def test_a_book_moved_to_deleted_is_a_missing_book_that_keeps_its_reading_position(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=5)
    library.pdf("Fiction/Shogun.pdf", pages=5)
    client = start_app(clock=clock)
    reader = Reader(client)
    reader.open_book("Kim")
    reader.read("Kim", page=3)
    reader.open_book("Shogun")
    reader.read("Shogun", page=2)
    kim = reader.ids["Kim"]

    assert delete(client, kim).status_code == 200

    assert reader.continue_reading() == ["Shogun"]
    assert client.get(f"/api/books/{kim}/position").json()["position"]["locator"] == {"type": "page", "value": 3}
    assert client.get("/api/reader-tabs").json()["book_ids"] == [reader.ids["Shogun"]]


def test_every_book_file_of_the_book_moves_and_the_same_name_twice_gets_a_number(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.copy("Fiction/Kim.pdf", "Classics/Kim.pdf")
    client = start_app()
    kim = book_ids(client)["Kim"]

    assert planned(client, kim) == [("Classics/Kim.pdf", "Deleted/Kim.pdf"), ("Fiction/Kim.pdf", "Deleted/Kim (1).pdf")]
    assert delete(client, kim).status_code == 200

    assert files_under(library.root) == ["Deleted/Kim (1).pdf", "Deleted/Kim.pdf"]
    assert book_ids(client) == {}


def test_a_name_already_taken_in_deleted_is_never_overwritten(library, start_app):
    library.pdf("Fiction/Kim.pdf", text="the Book")
    library.pdf("Deleted/Kim.pdf", text="deleted before")
    library.pdf("Deleted/Kim (1).pdf", text="deleted before that")
    before = {name: (library.root / "Deleted" / name).read_bytes() for name in ["Kim.pdf", "Kim (1).pdf"]}
    client = start_app()
    kim = book_ids(client)["Kim"]

    assert planned(client, kim) == [("Fiction/Kim.pdf", "Deleted/Kim (2).pdf")]
    assert delete(client, kim).status_code == 200

    assert {name: (library.root / "Deleted" / name).read_bytes() for name in before} == before
    assert (library.root / "Deleted/Kim (2).pdf").is_file()


def test_a_name_taken_between_planning_and_moving_is_still_not_overwritten(library, start_app):
    library.pdf("Fiction/Kim.pdf", text="the Book")
    client = start_app()
    kim = book_ids(client)["Kim"]
    assert planned(client, kim) == [("Fiction/Kim.pdf", "Deleted/Kim.pdf")]
    library.pdf("Deleted/Kim.pdf", text="arrived meanwhile")
    meanwhile = (library.root / "Deleted/Kim.pdf").read_bytes()

    assert delete(client, kim).status_code == 200

    assert (library.root / "Deleted/Kim.pdf").read_bytes() == meanwhile
    assert files_under(library.root) == ["Deleted/Kim (1).pdf", "Deleted/Kim.pdf"]


def test_a_book_whose_files_changed_since_the_plan_is_left_alone(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    kim = book_ids(client)["Kim"]
    library.copy("Fiction/Kim.pdf", "Classics/Kim.pdf")
    rescan(client)

    response = delete(client, kim, sources=["Fiction/Kim.pdf"])

    assert response.status_code == 409
    assert "changed" in response.json()["detail"]
    assert files_under(library.root) == ["Classics/Kim.pdf", "Fiction/Kim.pdf"]


def test_a_book_file_that_cant_be_moved_leaves_every_book_file_in_place(library, start_app):
    if os.geteuid() == 0:
        pytest.skip("root ignores file permissions")
    library.pdf("Classics/Kim.pdf")
    library.copy("Classics/Kim.pdf", "Fiction/Kim.pdf")  # moved second
    client = start_app()
    kim = book_ids(client)["Kim"]
    (library.root / "Fiction").chmod(0o555)  # as a file locked by another program
    try:
        response = delete(client, kim)
    finally:
        (library.root / "Fiction").chmod(0o755)

    assert response.status_code == 409
    assert "Nothing was moved" in response.json()["detail"]
    assert files_under(library.root) == ["Classics/Kim.pdf", "Fiction/Kim.pdf"]
    assert list(book_ids(client)) == ["Kim"]
    assert moved(client) == []
    assert not (library.root / "Deleted").exists()  # not left behind, empty


def test_a_book_file_reached_through_a_link_from_outside_the_library_is_not_moved(library, start_app, tmp_path):
    outside = tmp_path / "Elsewhere" / "Kim.pdf"
    outside.parent.mkdir()
    library.pdf("Fiction/Kim.pdf").rename(outside)
    (library.root / "Fiction/Kim.pdf").symlink_to(outside)
    client = start_app()
    kim = book_ids(client)["Kim"]

    response = delete(client, kim)

    assert response.status_code == 409
    assert outside.is_file() and (library.root / "Fiction/Kim.pdf").is_symlink()
    assert not (library.root / "Deleted").exists()


def test_a_deleted_folder_that_links_outside_the_library_is_not_used(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf")
    (tmp_path / "Elsewhere").mkdir()
    (library.root / "Deleted").symlink_to(tmp_path / "Elsewhere", target_is_directory=True)
    client = start_app()

    response = delete(client, book_ids(client)["Kim"])

    assert response.status_code == 409
    assert files_under(library.root) == ["Fiction/Kim.pdf"]
    assert list((tmp_path / "Elsewhere").iterdir()) == []


def test_deleted_and_duplicates_are_never_scanned_whatever_the_config_says(library, tmp_path):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Deleted/Shogun.pdf")
    library.pdf("duplicates/Kim (2).pdf")
    config = Config(library_root=library.root, excluded_folders=("Something else",))

    with TestClient(create_app(config), base_url=LOCAL) as client:
        scan_finished(client)
        assert list(book_ids(client)) == ["Kim"]


def test_undo_puts_the_book_back_with_its_reading_position(library, start_app, clock):
    library.pdf("Fiction/Kim.pdf", pages=5)
    library.copy("Fiction/Kim.pdf", "Classics/Kim.pdf")
    client = start_app(clock=clock)
    reader = Reader(client)
    reader.open_book("Kim")
    reader.read("Kim", page=4)
    kim = reader.ids["Kim"]
    action = delete(client, kim).json()["move"]
    assert moved(client) == [action]
    assert action["title"] == "Kim" and action["folder"] == "Deleted"

    response = undo(client, action["action_id"])

    assert response.status_code == 200, response.text
    assert files_under(library.root) == ["Classics/Kim.pdf", "Fiction/Kim.pdf"]
    assert book_ids(client) == {"Kim": kim}
    assert reader.continue_reading() == ["Kim"]
    assert moved(client) == []
    rescan(client)
    assert book_ids(client) == {"Kim": kim}


def test_undo_recreates_a_folder_that_has_gone(library, start_app):
    library.pdf("Fiction/Kipling/Kim.pdf")
    client = start_app()
    action = delete(client, book_ids(client)["Kim"]).json()["move"]
    (library.root / "Fiction/Kipling").rmdir()

    assert undo(client, action["action_id"]).status_code == 200

    assert files_under(library.root) == ["Fiction/Kipling/Kim.pdf"]


def test_undo_never_overwrites_what_now_sits_at_the_old_path(library, start_app):
    library.pdf("Fiction/Kim.pdf", text="the Book")
    client = start_app()
    action = delete(client, book_ids(client)["Kim"]).json()["move"]
    library.pdf("Fiction/Kim.pdf", text="a new download")
    newer = (library.root / "Fiction/Kim.pdf").read_bytes()

    response = undo(client, action["action_id"])

    assert response.status_code == 409
    assert "already" in response.json()["detail"]
    assert (library.root / "Fiction/Kim.pdf").read_bytes() == newer
    assert (library.root / "Deleted/Kim.pdf").is_file()


def test_a_move_whose_file_was_emptied_out_of_deleted_cannot_be_undone(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")
    client = start_app()
    ids = book_ids(client)
    kim = delete(client, ids["Kim"]).json()["move"]
    shogun = delete(client, ids["Shogun"]).json()["move"]
    assert [move["title"] for move in moved(client)] == ["Shogun", "Kim"]  # newest first

    (library.root / "Deleted/Kim.pdf").unlink()

    assert [move["title"] for move in moved(client)] == ["Shogun"]
    assert undo(client, kim["action_id"]).status_code == 409
    assert undo(client, shogun["action_id"]).status_code == 200


def test_nothing_moves_while_a_scan_is_running(library, start_app, held_fingerprints):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    kim = book_ids(client)["Kim"]
    sources = [source for source, _ in planned(client, kim)]
    held_fingerprints.paths.add(library.pdf("Fiction/Shogun.pdf"))
    client.post("/api/rescan")
    held_fingerprints.wait_until_reached()

    response = delete(client, kim, sources)

    assert response.status_code == 409
    assert "Scan" in response.json()["detail"]
    assert files_under(library.root) == ["Fiction/Kim.pdf", "Fiction/Shogun.pdf"]


def test_another_site_cannot_delete_a_book(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    kim = book_ids(client)["Kim"]

    response = client.post(
        f"/api/books/{kim}/delete", json={"from": ["Fiction/Kim.pdf"]}, headers={"Origin": "https://example.com"}
    )

    assert response.status_code == 403
    assert files_under(library.root) == ["Fiction/Kim.pdf"]


def test_a_book_file_that_cant_be_put_back_stays_recorded_so_it_can_be_undone(library, start_app, monkeypatch):
    library.pdf("Classics/Kim.pdf")
    library.copy("Classics/Kim.pdf", "Fiction/Kim.pdf")  # moved second
    client = start_app()
    kim = book_ids(client)["Kim"]
    link = os.link

    def drive_trouble(source, target, **options):  # the second move fails, and so does putting back the first
        if str(target).endswith(("Deleted/Kim (1).pdf", "Classics/Kim.pdf")):
            raise PermissionError(13, "The file is in use by another program")
        return link(source, target, **options)

    monkeypatch.setattr(os, "link", drive_trouble)
    response = delete(client, kim)
    monkeypatch.setattr(os, "link", link)

    assert response.status_code == 409
    assert "Classics/Kim.pdf" in response.json()["detail"]
    assert files_under(library.root) == ["Deleted/Kim.pdf", "Fiction/Kim.pdf"]
    assert list(book_ids(client)) == ["Kim"]  # still on the Shelf, from its other Book File
    [stuck] = moved(client)
    assert stuck["moves"] == [{"from": "Classics/Kim.pdf", "to": "Deleted/Kim.pdf"}]

    assert undo(client, stuck["action_id"]).status_code == 200
    assert files_under(library.root) == ["Classics/Kim.pdf", "Fiction/Kim.pdf"]


def test_another_book_moved_to_the_same_name_is_not_undone_as_the_first(library, start_app):
    library.pdf("Fiction/Kim.pdf", text="one edition")
    library.pdf("Classics/Kim.pdf", text="another edition")
    client = start_app()
    first, second = (book["book_id"] for book in client.get("/api/books").json()["books"])
    one = delete(client, first).json()["move"]
    (library.root / one["moves"][0]["to"]).unlink()  # emptied out of Deleted
    two = delete(client, second).json()["move"]
    assert two["moves"][0]["to"] == one["moves"][0]["to"]  # the name was free again

    assert [move["action_id"] for move in moved(client)] == [two["action_id"]]
    assert undo(client, one["action_id"]).status_code == 409
    assert files_under(library.root) == [two["moves"][0]["to"]]


def test_an_undone_moves_number_is_never_given_to_another(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")
    client = start_app()
    ids = book_ids(client)
    kim = delete(client, ids["Kim"]).json()["move"]
    assert undo(client, kim["action_id"]).status_code == 200

    shogun = delete(client, ids["Shogun"]).json()["move"]

    assert shogun["action_id"] != kim["action_id"]
    assert undo(client, kim["action_id"]).status_code == 409  # a stale Undo, from another window
    assert (library.root / "Deleted/Shogun.pdf").is_file()


def test_an_undo_that_fails_leaves_no_folders_behind(library, start_app, monkeypatch):
    library.pdf("Fiction/Kipling/Kim.pdf")
    client = start_app()
    action = delete(client, book_ids(client)["Kim"]).json()["move"]
    (library.root / "Fiction/Kipling").rmdir()
    (library.root / "Fiction").rmdir()

    def locked(source, target, **options):
        raise PermissionError(13, "The file is in use by another program")

    monkeypatch.setattr(os, "link", locked)
    response = undo(client, action["action_id"])

    assert response.status_code == 409
    assert not (library.root / "Fiction").exists()
    assert (library.root / "Deleted/Kim.pdf").is_file()


def test_a_book_file_that_is_a_link_moves_as_the_link(library, start_app):
    real = library.pdf("Misc - not books/Kim.pdf")
    (library.root / "Fiction").mkdir()
    (library.root / "Fiction/Kim.pdf").symlink_to(real)
    client = start_app()

    assert delete(client, book_ids(client)["Kim"]).status_code == 200

    assert (library.root / "Deleted/Kim.pdf").is_symlink()
    assert real.is_file() and os.stat(real).st_nlink == 1
