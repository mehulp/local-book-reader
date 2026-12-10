"""How many Books the Library holds: in total, and in each Category."""

from tests.conftest import rescan
from tests.test_shelf_filters import category_counts


def total(client) -> int:
    response = client.get("/api/categories")
    assert response.status_code == 200
    return response.json()["total"]


def test_each_category_counts_its_books(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf")
    library.pdf("Fiction/Game of Thrones/A Game of Thrones - George R R Martin.pdf")
    library.pdf("Non-fiction/Sapiens - Yuval Noah Harari.pdf")
    library.pdf("Loose Book.pdf")
    client = start_app()

    assert category_counts(client) == [("Fiction", 2), ("Non-fiction", 1), ("Uncategorized", 1)]
    assert total(client) == 4


def test_an_unreadable_book_counts(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Locked.pdf", password="secret")
    client = start_app()

    assert category_counts(client) == [("Fiction", 2)]
    assert total(client) == 2


def test_identical_book_files_count_once(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.copy("Fiction/Kim.pdf", "Fiction/Kipling/Kim (2).pdf")
    client = start_app()

    assert category_counts(client) == [("Fiction", 1)]
    assert total(client) == 1


def test_a_book_in_two_categories_counts_in_both_but_once_in_the_total(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")
    library.copy("Fiction/Kim.pdf", "Classics/Kim.pdf")
    client = start_app()

    assert category_counts(client) == [("Classics", 1), ("Fiction", 2)]
    assert total(client) == 2


def test_categories_differing_only_in_case_count_each_book_once(library, start_app):
    library.pdf("fiction/Kim.pdf")
    library.copy("fiction/Kim.pdf", "Fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")

    assert category_counts(start_app()) == [("Fiction", 2)]


def test_a_missing_book_does_not_count(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf")
    shogun = library.pdf("Fiction/Shogun.pdf")
    start_app()
    shogun.rename(tmp_path / "Shogun.pdf")
    client = start_app()

    assert category_counts(client) == [("Fiction", 1)]
    assert total(client) == 1


def test_the_counts_follow_a_rescan(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    library.pdf("Poetry/Gitanjali.pdf")
    (library.root / "Fiction/Kim.pdf").unlink()

    rescan(client)

    assert category_counts(client) == [("Poetry", 1)]
    assert total(client) == 1


def test_the_shelf_says_how_many_books_it_holds_however_narrowed(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling.pdf")
    library.pdf("Fiction/Shogun - James Clavell.pdf")
    library.pdf("Poetry/Gitanjali - Rabindranath Tagore.pdf")
    client = start_app()

    for params in [{}, {"category": "Poetry"}, {"search": "kipling"}, {"search": "no such book"}]:
        assert client.get("/api/books", params=params).json()["total"] == 3
