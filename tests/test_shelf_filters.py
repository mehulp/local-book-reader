"""Narrowing the Shelf down: by Category, by part of a Title, Author or folder name, or
both at once."""

import pytest


@pytest.fixture
def library_of_mixed_books(library):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages.pdf")
    library.pdf("Fiction/Game of Thrones/A Game of Thrones - George R R Martin_694pages.pdf")
    library.pdf("Fiction/Game of Thrones/A Clash of Kings - George R R Martin_768pages.pdf")
    library.pdf("Non-fiction/Hussain Zaidi/Black Friday - S Hussain Zaidi_320pages.pdf")
    library.pdf("Non-fiction/Dongri to Dubai - S. Hussain Zaidi.pdf")
    library.pdf("Non-fiction/Sapiens - Yuval Noah Harari.pdf")
    library.pdf("Poetry/Gitanjali - Rabindranath Tagore.pdf")
    return library


def titles(client, **params) -> list[str]:
    response = client.get("/api/books", params=params)
    assert response.status_code == 200
    return sorted(book["title"] for book in response.json()["books"])


def categories(client) -> list[str]:
    return [name for name, _ in category_counts(client)]


def category_counts(client) -> list[tuple[str, int]]:
    response = client.get("/api/categories")
    assert response.status_code == 200
    return [(category["name"], category["count"]) for category in response.json()["categories"]]


def test_categories_are_the_top_level_folders(library_of_mixed_books, start_app):
    assert categories(start_app()) == ["Fiction", "Non-fiction", "Poetry"]


def test_uncategorized_is_listed_last_and_only_when_a_book_sits_in_the_library_root(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()
    assert categories(client) == ["Fiction"]

    library.pdf("Loose Book.pdf")
    library.pdf("adventure/Treasure Island.pdf")
    library.pdf("Westerns/Shane.pdf")
    client = start_app()

    assert categories(client) == ["adventure", "Fiction", "Westerns", "Uncategorized"]


def test_excluded_and_dot_folders_are_not_categories(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Misc - not books/Electricity Bill.pdf")
    library.pdf(".trash/Deleted.pdf")

    assert categories(start_app()) == ["Fiction"]


def test_a_category_with_only_missing_books_is_not_listed(library, start_app, tmp_path):
    library.pdf("Fiction/Kim.pdf")
    poem = library.pdf("Poetry/Gitanjali.pdf")
    start_app()
    poem.rename(tmp_path / "Gitanjali.pdf")

    assert categories(start_app()) == ["Fiction"]


def test_filtering_by_a_category_shows_only_its_books(library_of_mixed_books, start_app):
    client = start_app()

    assert titles(client, category="Non-fiction") == ["Black Friday", "Dongri to Dubai", "Sapiens"]
    assert titles(client, category="Poetry") == ["Gitanjali"]


def test_the_category_filter_ignores_case(library_of_mixed_books, start_app):
    assert titles(start_app(), category="poetry") == ["Gitanjali"]


def test_a_book_with_copies_in_two_categories_is_in_both(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.copy("Fiction/Kim.pdf", "Classics/Kim.pdf")
    client = start_app()

    assert titles(client, category="Fiction") == ["Kim"]
    assert titles(client, category="Classics") == ["Kim"]


def test_filtering_by_uncategorized_shows_books_in_the_library_root(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Loose Book.pdf")

    assert titles(start_app(), category="Uncategorized") == ["Loose Book"]


def test_an_unknown_category_shows_nothing(library_of_mixed_books, start_app):
    assert titles(start_app(), category="Cookery") == []


def test_searching_an_author_finds_their_books(library_of_mixed_books, start_app):
    assert titles(start_app(), search="zaidi") == ["Black Friday", "Dongri to Dubai"]


def test_searching_a_folder_name_finds_the_books_in_it(library_of_mixed_books, start_app):
    assert titles(start_app(), search="game of thrones") == ["A Clash of Kings", "A Game of Thrones"]


def test_searching_part_of_a_title_finds_the_book(library_of_mixed_books, start_app):
    assert titles(start_app(), search="APIEN") == ["Sapiens"]


def test_search_looks_at_every_copy_of_a_book(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.copy("Fiction/Kim.pdf", "Self-help/Kipling/Kim.pdf")  # listed after Fiction's

    assert titles(start_app(), search="kipling") == ["Kim"]


def test_search_finds_an_author_named_only_by_another_copy(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.copy("Fiction/Kim.pdf", "Self-help/Kim - Rudyard Kipling.pdf")  # listed after Fiction's

    assert titles(start_app(), search="rudyard") == ["Kim"]


def test_searching_uncategorized_finds_books_in_the_library_root(library, start_app):
    library.pdf("Fiction/Kim.pdf")
    library.pdf("Loose Book.pdf")

    assert titles(start_app(), search="uncategorized") == ["Loose Book"]


def test_search_matches_within_one_folder_name_not_across_them(library_of_mixed_books, start_app):
    client = start_app()

    assert titles(client, search="n/Game") == []
    assert titles(client, search="/") == []


def test_categories_differing_only_in_case_are_one_category(library, start_app):
    library.pdf("fiction/Kim.pdf")
    library.pdf("Fiction/Shogun.pdf")
    client = start_app()

    assert categories(client) == ["Fiction"]
    assert titles(client, category="Fiction") == ["Kim", "Shogun"]


def test_search_does_not_look_at_the_rest_of_the_file_name(library, start_app):
    library.pdf("Fiction/Kim - Rudyard Kipling_351pages (2).pdf")

    client = start_app()

    assert titles(client, search="351pages") == []
    assert titles(client, search=".pdf") == []


def test_a_blank_search_shows_everything(library_of_mixed_books, start_app):
    client = start_app()

    assert titles(client, search="   ") == titles(client)
    assert len(titles(client)) == 7


def test_the_category_filter_and_search_combine(library_of_mixed_books, start_app):
    client = start_app()

    assert titles(client, category="Fiction", search="martin") == ["A Clash of Kings", "A Game of Thrones"]
    assert titles(client, category="Non-fiction", search="martin") == []
    assert titles(client, category="Fiction", search="KIM") == ["Kim"]


def test_two_editions_with_the_same_title_both_appear_told_apart_by_page_count(library, start_app):
    library.pdf("Non-fiction/Deep Work - Cal Newport.pdf", pages=3, text="one edition")
    library.pdf("Non-fiction/Self-help/Deep Work - Cal Newport.pdf", pages=5, text="another edition")

    response = start_app().get("/api/books", params={"search": "deep work"})

    found = [(book["title"], book["page_count"]) for book in response.json()["books"]]
    assert sorted(found) == [("Deep Work", 3), ("Deep Work", 5)]
