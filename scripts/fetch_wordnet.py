"""Download the pinned Open English WordNet release and build the Dictionary from it (ADR 0008).

The Dictionary is never fetched at runtime: run this once after cloning (and the deploy
step runs it when the file is missing). The release is checked against a pinned SHA-256
before it is read. A Dictionary already built from this edition is left as it is.
"""

import hashlib
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))  # the reader package, from the deploy step's own Python too

from reader.dictionary import DICTIONARY, IrregularForm, Synset, Word, edition, write  # noqa: E402

# The "+" edition: the common words and also proper names (Paris, Kipling, the
# Peloponnesian War), which the plain edition leaves out. Books are full of them.
EDITION = "2026+"
SHA256 = "28c4e69e6efa1754a4cf38e48520548cdd70a67371dbe82d83f9df0a9b5feae5"
URL = "https://github.com/globalwordnet/english-wordnet/releases/download/2026-edition/english-wordnet-2026-plus-json.zip"

# The release's parts of speech; "s" is an adjective satellite ("ample", under "good").
PARTS_OF_SPEECH = {"n": "noun", "v": "verb", "a": "adjective", "s": "adjective", "r": "adverb"}
SYNSET_FILES = ("noun.", "verb.", "adj.", "adv.")  # src/yaml/noun.animal.json and the like


def main(target: Path = DICTIONARY) -> int:
    if edition(target) == EDITION:
        print(f"Open English WordNet {EDITION} already built at {target}")
        return 0

    print(f"Downloading Open English WordNet {EDITION} ...")
    with urllib.request.urlopen(URL) as response:
        data = response.read()

    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        print(f"Checksum mismatch: expected {SHA256}, got {digest}", file=sys.stderr)
        return 1

    print(f"Building the Dictionary at {target} ...")
    with zipfile.ZipFile(io.BytesIO(data)) as release:
        write(target, *read_release(release), edition=EDITION)
    print(f"Open English WordNet {EDITION} built at {target}")
    return 0


def read_release(release: zipfile.ZipFile) -> tuple[list[Synset], list[Word], list[IrregularForm]]:
    """The release's synsets, its words with their senses in order, and their irregular forms.

    A word's entry lists its senses' synsets by part of speech, the commonest first, and any
    forms the suffix rules can't undo. A word spelt the same with two origins ("bass") has a
    key for each ("n-1", "n-2"); here they're one word again, in that order."""
    synsets: list[Synset] = []
    senses: dict[tuple[str, str], list[str]] = {}
    irregular_forms: list[IrregularForm] = []
    for name in sorted(release.namelist()):
        file = name.rsplit("/", 1)[-1]
        if file.startswith("entries-"):
            for lemma, parts in json.loads(release.read(name)).items():
                for key in sorted(parts):
                    pos = PARTS_OF_SPEECH[key.split("-")[0]]
                    body = parts[key]
                    senses.setdefault((lemma, pos), []).extend(sense["synset"] for sense in body["sense"])
                    irregular_forms.extend(IrregularForm(form, pos, lemma) for form in body.get("form", []))
        elif file.startswith(SYNSET_FILES):
            for synset_id, synset in json.loads(release.read(name)).items():
                synsets.append(
                    Synset(
                        id=synset_id,
                        definition="; ".join(synset["definition"]),
                        examples=tuple(_text(example) for example in synset.get("example", [])),
                        members=tuple(synset["members"]),
                    )
                )
    words = [Word(lemma, pos, tuple(dict.fromkeys(ids))) for (lemma, pos), ids in senses.items()]
    return synsets, words, irregular_forms


def _text(example: str | dict) -> str:
    return example if isinstance(example, str) else example["text"]  # some name their source too


if __name__ == "__main__":
    sys.exit(main())
