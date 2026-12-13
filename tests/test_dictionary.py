"""Looking a word up in the offline Dictionary (#50, ADR 0008): its definitions by part of
speech, with examples and synonyms, found from the word as typed or from its base forms by
WordNet's morphology, and never touching the Library."""

from pathlib import Path

import pytest

from reader.config import Config
from tests.dictionary import SampleDictionary, Sense


@pytest.fixture
def sample(dictionary: SampleDictionary) -> SampleDictionary:
    dictionary.word(
        "wolf",
        "noun",
        Sense("a wild dog that hunts in packs", examples=["a wolf howled"]),
        Sense("a man who chases women", synonyms=["womanizer", "skirt_chaser"]),
    )
    dictionary.word("wolf", "verb", Sense("eat hastily", examples=["he wolfed down his lunch"], synonyms=["bolt"]))
    dictionary.irregular("wolves", "noun", "wolf")
    dictionary.word("run", "noun", Sense("a score in baseball"))
    dictionary.word("run", "verb", Sense("move fast on foot", synonyms=["race"]), Sense("be in charge of", synonyms=["operate"]))
    dictionary.irregular("ran", "verb", "run")
    dictionary.word("good", "adjective", Sense("having desirable qualities"))
    dictionary.word("well", "adverb", Sense("in a good way"))
    dictionary.word("better", "verb", Sense("improve on"))
    dictionary.irregular("better", "adjective", "good")
    dictionary.irregular("better", "adverb", "well")
    dictionary.word("find", "verb", Sense("come upon"))
    dictionary.word("found", "verb", Sense("set up or establish"))
    dictionary.irregular("found", "verb", "find")
    dictionary.word("ice_cream", "noun", Sense("a frozen dessert"))
    dictionary.word("o'clock", "adverb", Sense("according to the clock"))
    dictionary.word("book", "noun", Sense("a written work"))
    return dictionary


def look_up(client, word: str):
    return client.get("/api/dictionary", params={"word": word})


def entries(client, word: str) -> list[tuple[str, str]]:
    response = look_up(client, word)
    assert response.status_code == 200, response.text
    return [(entry["lemma"], entry["pos"]) for entry in response.json()["entries"]]


def test_a_word_gets_its_senses_by_part_of_speech_with_examples_and_synonyms(start_app, sample):
    client = start_app(dictionary=sample.path)

    assert look_up(client, "wolf").json() == {
        "query": "wolf",
        "found": True,
        "entries": [
            {
                "lemma": "wolf",
                "pos": "noun",
                "senses": [
                    {"definition": "a wild dog that hunts in packs", "examples": ["a wolf howled"], "synonyms": []},
                    {"definition": "a man who chases women", "examples": [], "synonyms": ["womanizer", "skirt chaser"]},
                ],
            },
            {
                "lemma": "wolf",
                "pos": "verb",
                "senses": [{"definition": "eat hastily", "examples": ["he wolfed down his lunch"], "synonyms": ["bolt"]}],
            },
        ],
    }


def test_a_synonym_lists_the_others_but_never_itself(start_app, sample):
    client = start_app(dictionary=sample.path)

    [entry] = look_up(client, "skirt chaser").json()["entries"]

    assert entry["lemma"] == "skirt chaser"
    assert entry["senses"] == [{"definition": "a man who chases women", "examples": [], "synonyms": ["wolf", "womanizer"]}]


@pytest.mark.parametrize(
    "typed, found",
    [
        ("running", [("run", "verb")]),  # a suffix rule, and the doubled n undone
        ("wolves", [("wolf", "noun")]),  # an irregular form
        ("ran", [("run", "verb")]),
        ("books", [("book", "noun")]),  # "boo" isn't a word, so isn't offered
        ("runs", [("run", "noun"), ("run", "verb")]),  # by part of speech: noun, verb, adjective, adverb
    ],
)
def test_an_inflected_form_finds_its_base_form(start_app, sample, typed, found):
    client = start_app(dictionary=sample.path)

    assert entries(client, typed) == found


def test_the_word_as_typed_comes_first_then_irregular_bases_by_part_of_speech(start_app, sample):
    client = start_app(dictionary=sample.path)

    assert entries(client, "better") == [("better", "verb"), ("good", "adjective"), ("well", "adverb")]
    assert entries(client, "found") == [("found", "verb"), ("find", "verb")]


def test_case_curly_apostrophes_punctuation_and_spaces_are_tidied_away(start_app, sample):
    client = start_app(dictionary=sample.path)

    assert look_up(client, "  “Wolves,” ").json()["query"] == "Wolves"
    assert entries(client, "  “Wolves,” ") == [("wolf", "noun")]
    assert entries(client, "O’Clock") == [("o'clock", "adverb")]
    assert entries(client, "ice \t  cream.") == [("ice cream", "noun")]
    assert entries(client, "ice creams") == [("ice cream", "noun")]
    assert entries(client, "( “ wolves ” ),") == [("wolf", "noun")]


def test_of_lemmas_told_apart_by_capitals_the_one_spelt_as_typed_comes_first(start_app, dictionary):
    dictionary.word("Bush", "noun", Sense("a president of the United States"))
    dictionary.word("bush", "noun", Sense("a low woody plant"))
    client = start_app(dictionary=dictionary.path)

    assert entries(client, "bush") == [("bush", "noun"), ("Bush", "noun")]
    assert entries(client, "Bush") == [("Bush", "noun"), ("bush", "noun")]
    assert entries(client, "bushes") == [("bush", "noun"), ("Bush", "noun")]  # lower-case first


def test_an_unknown_word_is_not_found(start_app, sample):
    client = start_app(dictionary=sample.path)

    assert look_up(client, "xyzzy").json() == {"query": "xyzzy", "found": False, "entries": []}


@pytest.mark.parametrize("typed", ["", "   ", "“…”", "1984", "--", "a" * 65], ids=lambda typed: repr(typed[:8]))
def test_nothing_to_look_up_is_refused(start_app, sample, typed):
    client = start_app(dictionary=sample.path)

    response = look_up(client, typed)

    assert response.status_code == 422
    assert "64 characters" in response.json()["detail"]


def test_a_word_of_64_letters_is_looked_up(start_app, sample):
    client = start_app(dictionary=sample.path)

    assert look_up(client, "a" * 64).json()["found"] is False


def test_without_a_dictionary_lookups_say_so_and_the_shelf_still_works(start_app, library):
    library.pdf("Fiction/Kim.pdf")
    client = start_app()  # given no Dictionary

    response = look_up(client, "wolf")

    assert response.status_code == 503
    assert response.json() == {
        "detail": "The Dictionary isn't installed. Deploy again to add it.",
        "reason": "dictionary_missing",
    }
    assert [book["title"] for book in client.get("/api/books").json()["books"]] == ["Kim"]


def test_a_file_that_isnt_a_dictionary_is_as_good_as_none(start_app, tmp_path):
    garbled = tmp_path / "dictionary.sqlite"
    garbled.write_bytes(b"not a database at all " * 100)
    client = start_app(dictionary=garbled)

    response = look_up(client, "wolf")

    assert (response.status_code, response.json()["reason"]) == (503, "dictionary_missing")


class TestWithoutTheLibraryDrive:
    @pytest.fixture
    def config(self, tmp_path) -> Config:
        return Config(library_root=tmp_path / "E drive" / "Pdf books")  # the drive isn't plugged in

    def test_a_lookup_still_works(self, start_app, sample):
        client = start_app(dictionary=sample.path, wait_for_scan=False)
        assert client.get("/api/library").json()["available"] is False

        assert entries(client, "wolves") == [("wolf", "noun")]


def test_the_dictionary_file_is_never_written_to(start_app, sample):
    before = sample.path.read_bytes()
    client = start_app(dictionary=sample.path)

    for word in ["wolf", "running", "xyzzy", "better"]:
        look_up(client, word)

    assert sample.path.read_bytes() == before
    assert sorted(path.name for path in Path(sample.path.parent).iterdir()) == ["dictionary.sqlite"]  # no journal
