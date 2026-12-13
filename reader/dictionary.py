"""The Dictionary (ADR 0008): a read-only SQLite file built from Open English WordNet, and
lookups in it that find a typed word's base forms by WordNet's own morphology ("morphy").

The file is written once, by `write`, from WordNet's synsets, its words' senses in order,
and its irregular forms: by scripts/fetch_wordnet.py from the release, and by the tests
from a few sample entries. The reader only ever opens it read-only.

Standard library only: the fetch script imports this from the deploy step's own Python,
which may be reading the repository over the WSL share (\\\\wsl.localhost\\...)."""

import json
import os
import re
import shutil
import sqlite3
import tempfile
import unicodedata
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, NamedTuple

DICTIONARY = Path(__file__).parent / "dictionary.sqlite"  # built by scripts/fetch_wordnet.py; gitignored
PartOfSpeech = Literal["noun", "verb", "adjective", "adverb"]
PARTS_OF_SPEECH: tuple[PartOfSpeech, ...] = ("noun", "verb", "adjective", "adverb")  # the order entries come in
LONGEST_WORD = 64  # characters, after the word is tidied

# WordNet's suffix rules, in its order: an ending, and what replaces it.
SUFFIX_RULES: dict[PartOfSpeech, list[tuple[str, str]]] = {
    "noun": [("s", ""), ("ses", "s"), ("xes", "x"), ("zes", "z"), ("ches", "ch"), ("shes", "sh"), ("men", "man"), ("ies", "y")],
    "verb": [("s", ""), ("ies", "y"), ("es", "e"), ("es", ""), ("ed", "e"), ("ed", ""), ("ing", "e"), ("ing", "")],
    "adjective": [("er", ""), ("est", ""), ("er", "e"), ("est", "e")],
    "adverb": [],
}
UNDOUBLED_AFTER = ("ing", "ed")  # running → runn → run; stopped → stopp → stop
VOWELS = set("aeiou")
APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u02bc": "'"})  # ’ ‘ ʼ


@dataclass(frozen=True)
class Synset:
    """One sense shared by its members, which are each other's synonyms."""

    id: str
    definition: str
    examples: tuple[str, ...]
    members: tuple[str, ...]


@dataclass(frozen=True)
class WordSense:
    """A lemma in one part of speech having one of its senses. A lemma's senses are written
    in the order given, the commonest first."""

    lemma: str
    pos: PartOfSpeech
    synset: str


@dataclass(frozen=True)
class IrregularForm:
    """A form WordNet's suffix rules can't undo: wolves → wolf, ran → run, better → good."""

    form: str
    pos: PartOfSpeech
    base: str


class Headword(NamedTuple):
    """What an entry is for: a lemma in one part of speech."""

    lemma: str
    pos: PartOfSpeech


class DictionaryMissing(Exception):
    """The Dictionary file isn't there, or can't be read as one."""


class NotAWord(ValueError):
    """Nothing to look up: empty, too long, or without a letter."""


SCHEMA = """
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE synsets (id INTEGER PRIMARY KEY, definition TEXT NOT NULL, examples TEXT NOT NULL, members TEXT NOT NULL);
CREATE TABLE senses (key TEXT NOT NULL, lemma TEXT NOT NULL, pos TEXT NOT NULL, rank INTEGER NOT NULL, synset INTEGER NOT NULL);
CREATE INDEX senses_by_key ON senses (key, pos, lemma, rank);
CREATE TABLE irregular_forms (form TEXT NOT NULL, pos TEXT NOT NULL, base TEXT NOT NULL);
CREATE INDEX irregular_forms_by_form ON irregular_forms (form, pos);
"""


def write(
    path: Path, synsets: list[Synset], senses: list[WordSense], irregular_forms: list[IrregularForm], edition: str
) -> None:
    """Write the Dictionary file at `path`, replacing any there. It's built on this machine's
    own disk, never on a network share, and appears at `path` whole or not at all."""
    numbers = {synset.id: number for number, synset in enumerate(synsets, start=1)}
    ranks: dict[Headword, list[str]] = {}
    for sense in senses:
        held = ranks.setdefault(Headword(sense.lemma, sense.pos), [])
        if sense.synset not in held:  # the same sense twice is one sense
            held.append(sense.synset)
    with tempfile.TemporaryDirectory() as building_in:
        built = Path(building_in) / path.name
        connection = sqlite3.connect(built)
        try:
            with connection:
                connection.executescript(SCHEMA)
                connection.execute("INSERT INTO meta VALUES ('edition', ?)", (edition,))
                connection.executemany(
                    "INSERT INTO synsets VALUES (?, ?, ?, ?)",
                    [
                        (numbers[s.id], s.definition, json.dumps(list(s.examples)), json.dumps(list(s.members)))
                        for s in synsets
                    ],
                )
                connection.executemany(
                    "INSERT INTO senses VALUES (?, ?, ?, ?, ?)",
                    [
                        (_key(headword.lemma), headword.lemma, headword.pos, rank, numbers[synset])
                        for headword, synset_ids in ranks.items()
                        for rank, synset in enumerate(synset_ids)
                    ],
                )
                connection.executemany(
                    "INSERT INTO irregular_forms VALUES (?, ?, ?)",
                    [(_key(irregular.form), irregular.pos, irregular.base) for irregular in irregular_forms],
                )
            connection.execute("VACUUM")
        finally:
            connection.close()
        arriving = path.with_name(path.name + ".building")
        shutil.copyfile(built, arriving)
        os.replace(arriving, path)


def edition(path: Path) -> str | None:
    """The WordNet edition the file was built from; None if there's no readable file."""
    try:
        with _open(path) as connection:
            row = connection.execute("SELECT value FROM meta WHERE key = 'edition'").fetchone()
    except DictionaryMissing:
        return None
    return row[0] if row else None


def tidy(word: str) -> str:
    """The word as looked up: curly apostrophes made straight, punctuation and spaces around
    it trimmed, and runs of spaces inside it made one, as in "ice cream"."""
    word = " ".join(word.translate(APOSTROPHES).split())
    start, end = 0, len(word)
    while start < end and _is_trimmed(word[start]):
        start += 1
    while end > start and _is_trimmed(word[end - 1]):
        end -= 1
    return word[start:end]


def look_up(path: Path, typed: str) -> dict:
    """The typed word's entries: for each base form it may be, its senses, with their
    definitions, examples and synonyms. Raises NotAWord or DictionaryMissing."""
    query = tidy(typed)
    if not query or len(query) > LONGEST_WORD or not any(character.isalpha() for character in query):
        raise NotAWord(query)
    with _open(path) as connection:
        entries = [_entry(connection, headword) for headword in _headwords(connection, query)]
    return {"query": query, "found": bool(entries), "entries": entries}


def _is_trimmed(character: str) -> bool:
    return character.isspace() or unicodedata.category(character).startswith("P")


def _open(path: Path) -> "_DictionarySession":
    """Read-only and immutable: the reader never writes to it, and nobody else changes it
    while it's open (ADR 0008)."""
    if not path.is_file():
        raise DictionaryMissing(path)
    connection = None
    try:
        connection = sqlite3.connect(_read_only_uri(path), uri=True)
        connection.execute("SELECT 1 FROM senses LIMIT 1")
    except sqlite3.Error as error:
        if connection is not None:
            connection.close()
        raise DictionaryMissing(path) from error
    return _DictionarySession(connection)


def _read_only_uri(path: Path) -> str:
    """SQLite's URI for the file, read-only and immutable. SQLite takes no host in a URI, so
    a share's path (//wsl.localhost/Ubuntu/...) goes in the path, after an empty one."""
    location = path.resolve().as_posix()
    if not location.startswith("/"):  # C:/Users/...
        location = "/" + location
    return f"file://{urllib.parse.quote(location, safe='/:')}?mode=ro&immutable=1"


class _DictionarySession:
    """An open Dictionary, for one `with` block: closed at its end, and any database error
    in it is DictionaryMissing (a file that isn't a Dictionary after all)."""

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def __enter__(self) -> sqlite3.Connection:
        return self.connection

    def __exit__(self, kind, error, traceback) -> None:
        self.connection.close()
        if isinstance(error, sqlite3.Error):
            raise DictionaryMissing() from error


def _headwords(connection: sqlite3.Connection, typed: str) -> list[Headword]:
    """Morphy: the headwords the typed word may be, without repeats. First the word itself,
    then the irregular forms' bases, then what the suffix rules give that WordNet has; each
    of those by noun, verb, adjective and adverb. Of lemmas told apart only by capitals
    (bush, Bush), the one spelt as typed comes first, then the lower-case one."""
    word = _key(typed)
    found: list[Headword] = []

    def add(headwords) -> None:
        for headword in headwords:
            if headword not in found:
                found.append(headword)

    def spelt(key: str, pos: PartOfSpeech, preferred: str) -> list[Headword]:
        rows = connection.execute(
            "SELECT DISTINCT lemma FROM senses WHERE key = ? AND pos = ? ORDER BY lemma != ?, lemma != key, lemma",
            (key, pos, preferred),
        )
        return [Headword(lemma, pos) for (lemma,) in rows]

    for pos in PARTS_OF_SPEECH:
        add(spelt(word, pos, typed))
    for pos in PARTS_OF_SPEECH:
        bases = connection.execute("SELECT base FROM irregular_forms WHERE form = ? AND pos = ?", (word, pos))
        add(Headword(base, pos) for (base,) in bases if Headword(base, pos) in spelt(_key(base), pos, base))
    for pos in PARTS_OF_SPEECH:
        for stem in _stems(word, pos):
            add(spelt(stem, pos, stem))
    return found


def _stems(word: str, pos: PartOfSpeech) -> list[str]:
    stems = []
    for ending, replacement in SUFFIX_RULES[pos]:
        if word.endswith(ending) and len(word) > len(ending):
            stem = word[: -len(ending)]
            stems.append(stem + replacement)
            if ending in UNDOUBLED_AFTER and not replacement and _doubled_consonant(stem):
                stems.append(stem[:-1])
    return stems


def _doubled_consonant(stem: str) -> bool:
    return len(stem) >= 3 and stem[-1] == stem[-2] and stem[-1].isalpha() and stem[-1] not in VOWELS


def _entry(connection: sqlite3.Connection, headword: Headword) -> dict:
    rows = connection.execute(
        """SELECT synsets.definition, synsets.examples, synsets.members FROM senses
           JOIN synsets ON synsets.id = senses.synset
           WHERE senses.key = ? AND senses.pos = ? AND senses.lemma = ? ORDER BY senses.rank""",
        (_key(headword.lemma), headword.pos, headword.lemma),
    )
    senses = [
        {
            "definition": definition,
            "examples": json.loads(examples),
            "synonyms": [_shown(member) for member in json.loads(members) if member != headword.lemma],
        }
        for definition, examples, members in rows
    ]
    return {"lemma": _shown(headword.lemma), "pos": headword.pos, "senses": senses}


def _shown(lemma: str) -> str:
    return re.sub(r"_+", " ", lemma)


def _key(lemma: str) -> str:
    """What a lemma is found by: as shown, lower-cased."""
    return _shown(lemma).lower()
