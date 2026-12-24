"""A scan says which Books it added, by Title, so a Rescan can tell the reader (#65). A Book is
added when the Reader State hadn't known it before."""

from tests.conftest import rescan, scan_finished
from tests.test_shelf import shelf


def last_scan(status: dict) -> dict:
    return status["last_scan"]


def test_before_any_scan_has_finished_there_is_nothing_to_report(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app(wait_for_scan=False)

    status = client.get("/api/scan-status").json()
    scan_finished(client)

    assert last_scan(status) in ({"id": 0, "added": []}, {"id": 1, "added": ["Kim"]})  # it may already be done


def test_a_rescan_lists_the_titles_of_the_books_it_added_and_a_later_one_forgets_them(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    library.pdf("Fiction/Shogun - James Clavell.pdf")
    library.pdf("Non-fiction/Dune.pdf")
    for rel_path in ("Fiction/Shogun - James Clavell.pdf", "Non-fiction/Dune.pdf"):
        library.age(rel_path, seconds=60)

    first = last_scan(rescan(client))
    second = last_scan(rescan(client))

    assert first["added"] == ["Dune", "Shogun"]  # by Title, in order
    assert second["added"] == []
    assert second["id"] == first["id"] + 1


def test_the_scan_at_launch_reports_the_books_it_found(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")

    client = start_app()

    assert last_scan(client.get("/api/scan-status").json())["added"] == ["Kim", "Shogun"]


def test_a_book_whose_file_goes_missing_and_comes_back_is_not_added_again(library, start_app):
    kim = library.pdf("Fiction/Kim.pdf")
    client = start_app()
    content = kim.read_bytes()
    kim.unlink()
    rescan(client)
    assert "Kim" not in shelf(client)  # Missing

    kim.write_bytes(content)
    library.age("Fiction/Kim.pdf", seconds=60)

    assert last_scan(rescan(client))["added"] == []
    assert "Kim" in shelf(client)


def test_a_file_replaced_in_place_is_not_a_book_added(library, start_app):
    library.pdf("Fiction/Kim.pdf", text="a poor scan")
    client = start_app()
    library.pdf("Fiction/Kim.pdf", text="a better scan")
    library.age("Fiction/Kim.pdf", seconds=60)

    status = rescan(client)

    assert last_scan(status)["added"] == []
    assert "Kim" in shelf(client)


def test_a_file_still_being_written_is_added_by_the_scan_that_takes_it(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")
    library.age("Fiction/Shogun.pdf", seconds=5)  # still being copied in
    client = start_app()
    assert last_scan(client.get("/api/scan-status").json())["added"] == ["Kim"]

    library.age("Fiction/Shogun.pdf", seconds=60)

    assert last_scan(rescan(client))["added"] == ["Shogun"]

