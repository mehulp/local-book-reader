"""Builds sample Dictionaries on disk for tests (ADR 0008).

Tests describe a Dictionary in domain terms ("run, a verb: move fast by using one's feet,
with the synonym race; ran is an irregular form of run") and this writes the file with the
reader's own builder, as scripts/fetch_wordnet.py does from the WordNet release. Tests
never download WordNet.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from reader.dictionary import IrregularForm, Synset, WordSense, write


@dataclass(frozen=True)
class Sense:
    """One meaning of a word, shared with its synonyms."""

    definition: str
    examples: Sequence[str] = ()
    synonyms: Sequence[str] = ()


class SampleDictionary:
    """The file is written afresh after each word or irregular form, so it always says
    everything described so far. Nothing is written until something is described."""

    def __init__(self, path: Path, edition: str = "sample"):
        """`edition` is the WordNet edition the file says it was built from."""
        self.path = path
        self.edition = edition
        self._words: list[tuple[str, str, tuple[Sense, ...]]] = []
        self._irregular_forms: list[IrregularForm] = []

    def word(self, lemma: str, pos: str, *senses: Sense) -> None:
        """A lemma in one part of speech (noun, verb, adjective or adverb), with its senses,
        commonest first. Each synonym gets the sense too, after any of its own so far."""
        self._words.append((lemma, pos, senses))
        self._write()

    def irregular(self, form: str, pos: str, base: str) -> None:
        """A form the suffix rules can't undo, as in WordNet's exception lists."""
        self._irregular_forms.append(IrregularForm(form, pos, base))
        self._write()

    def _write(self) -> None:
        synsets: list[Synset] = []
        senses: list[WordSense] = []
        for lemma, pos, word_senses in self._words:
            for sense in word_senses:
                synset = Synset(
                    id=str(len(synsets) + 1),
                    definition=sense.definition,
                    examples=tuple(sense.examples),
                    members=(lemma, *sense.synonyms),
                )
                synsets.append(synset)
                senses.extend(WordSense(member, pos, synset.id) for member in synset.members)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        write(self.path, synsets, senses, self._irregular_forms, edition=self.edition)
