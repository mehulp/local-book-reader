"""The Dictionary (ADR 0008): a read-only SQLite file built from Open English WordNet, and
lookups in it that find a typed word's base forms by WordNet's own morphology ("morphy").

The file is written once, by `write`, from WordNet's synsets, its words' senses in order,
and its irregular forms: by scripts/fetch_wordnet.py from the release, and by the tests
from a few sample entries. The reader only ever opens it read-only.

Standard library only: the fetch script imports this from the deploy step's own Python."""

import json
import os
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from pathlib import Path

DICTIONARY = Path(__file__).parent / "dictionary.sqlite"  # built by scripts/fetch_wordnet.py; gitignored
PARTS_OF_SPEECH = ("noun", "verb", "adjective", "adverb")  # the order entries are listed in
LONGEST_WORD = 64  # characters, after the word is tidied

# WordNet's suffix rules, in its order: an ending, and what replaces it.
SUFFIX_RULES = {
    "noun": [("s", ""), ("ses", "s"), ("xes", "x"), ("zes", "z"), ("ches", "ch"), ("shes", "sh"), ("men", "man"), ("ies", "y")],
    "verb": [("s", ""), ("ies", "y"), ("es", "e"), ("es", ""), ("ed", "e"), ("ed", ""), ("ing", "e"), ("ing", "")],
    "adjective": [("er", ""), ("est", ""), ("er", "e"), ("est", "e")],
    "adverb": [],
}
UNDOUBLED_AFTER = ("ing", "ed")  # running → runn → run; stopped → stopp → stop
VOWELS = set("aeiou")
APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʼ": "'"})


@dataclass(frozen=True)
class Synset:
    """One sense shared by its members, which are each other's synonyms."""

    id: str
    definition: str
    examples: tuple[str, ...]
    members: tuple[str, ...]


@dataclass(frozen=True)
class Word:
    """A lemma in one part of speech, and its senses' synsets, most common first."""

    lemma: str
    pos: str
    synsets: tuple[str, ...]


@dataclass(frozen=True)
class IrregularForm:
    """A form WordNet's suffix rules can't undo: wolves → wolf, ran → run, better → good."""

    form: str
    pos: str
    base: str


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


def write(path: Path, synsets: list[Synset], words: list[Word], irregular_forms: list[IrregularForm], edition: str) -> None:
    """Write the Dictionary file at `path`, replacing any there. It appears whole or not at
    all, so a build cut short never leaves a file that looks finished."""
    numbers = {synset.id: number for number, synset in enumerate(synsets, start=1)}
    building = path.with_name(path.name + ".building")
    building.unlink(missing_ok=True)
    connection = sqlite3.connect(building)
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
                    (_key(word.lemma), word.lemma, word.pos, rank, numbers[synset])
                    for word in words
                    for rank, synset in enumerate(word.synsets)
                ],
            )
            connection.executemany(
                "INSERT INTO irregular_forms VALUES (?, ?, ?)",
                [(_key(irregular.form), irregular.pos, irregular.base) for irregular in irregular_forms],
            )
        connection.execute("VACUUM")
    finally:
        connection.close()
    os.replace(building, path)


def edition(path: Path) -> str | None:
    """The WordNet edition the file was built from; None if there's no readable file."""
    try:
        with _open(path) as connection:
            return connection.execute("SELECT value FROM meta WHERE key = 'edition'").fetchone()[0]
    except DictionaryMissing:
        return None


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
        entries = [_entry(connection, lemma, pos) for lemma, pos in _base_forms(connection, _key(query))]
    return {"query": query, "found": bool(entries), "entries": entries}


def _is_trimmed(character: str) -> bool:
    return character.isspace() or unicodedata.category(character)[0] in "PS"


def _open(path: Path) -> "_Closing":
    """Read-only and immutable: the reader never writes to it, and nobody else changes it
    while it's open (ADR 0008)."""
    if not path.is_file():
        raise DictionaryMissing(path)
    connection = None
    try:
        connection = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro&immutable=1", uri=True)
        connection.execute("SELECT 1 FROM senses LIMIT 1")
    except sqlite3.Error as error:
        if connection is not None:
            connection.close()
        raise DictionaryMissing(path) from error
    return _Closing(connection)


class _Closing:
    """A connection that closes at the end of its `with` block, and turns any database
    error in it into DictionaryMissing (a file that isn't a Dictionary after all)."""

    def __init__(self, connection: sqlite3.Connection):
        self.connection = connection

    def __enter__(self) -> sqlite3.Connection:
        return self.connection

    def __exit__(self, kind, error, traceback) -> None:
        self.connection.close()
        if isinstance(error, sqlite3.Error):
            raise DictionaryMissing() from error


def _base_forms(connection: sqlite3.Connection, word: str) -> list[tuple[str, str]]:
    """Morphy: the (lemma, part of speech) pairs the word may be, without repeats. First the
    word itself, then the irregular forms' bases, then what the suffix rules give that
    WordNet has; each of those by noun, verb, adjective and adverb."""
    found: list[tuple[str, str]] = []

    def add(pairs) -> None:
        for pair in pairs:
            if pair not in found:
                found.append(pair)

    def lemmas(key: str, pos: str) -> list[tuple[str, str]]:
        rows = connection.execute("SELECT DISTINCT lemma FROM senses WHERE key = ? AND pos = ? ORDER BY lemma", (key, pos))
        return [(lemma, pos) for (lemma,) in rows]

    for pos in PARTS_OF_SPEECH:
        add(lemmas(word, pos))
    for pos in PARTS_OF_SPEECH:
        bases = connection.execute("SELECT base FROM irregular_forms WHERE form = ? AND pos = ?", (word, pos))
        add((lemma, pos) for (base,) in bases for lemma, _ in lemmas(_key(base), pos) if lemma == base)
    for pos in PARTS_OF_SPEECH:
        for stem in _stems(word, pos):
            add(lemmas(stem, pos))
    return found


def _stems(word: str, pos: str) -> list[str]:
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


def _entry(connection: sqlite3.Connection, lemma: str, pos: str) -> dict:
    rows = connection.execute(
        """SELECT synsets.definition, synsets.examples, synsets.members FROM senses
           JOIN synsets ON synsets.id = senses.synset
           WHERE senses.key = ? AND senses.pos = ? AND senses.lemma = ? ORDER BY senses.rank""",
        (_key(lemma), pos, lemma),
    )
    senses = [
        {
            "definition": definition,
            "examples": json.loads(examples),
            "synonyms": [_shown(member) for member in json.loads(members) if member != lemma],
        }
        for definition, examples, members in rows
    ]
    return {"lemma": _shown(lemma), "pos": pos, "senses": senses}


def _shown(lemma: str) -> str:
    return re.sub(r"_+", " ", lemma)


def _key(lemma: str) -> str:
    """What a lemma is found by: as shown, lower-cased."""
    return _shown(lemma).lower()
