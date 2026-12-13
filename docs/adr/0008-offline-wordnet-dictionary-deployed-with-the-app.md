# The Dictionary is a read-only WordNet SQLite file, built once and deployed with the app

**Status (2026-12-12):** accepted with the Phase 4 spec (#45).

Phase 4 adds word lookups (definitions, parts of speech and synonyms) while reading. The reader is offline, so the data must ship with it.

## Decision

- **Source: [Open English WordNet](https://en-word.net/),** a pinned yearly release under CC BY 4.0. It is the maintained successor to Princeton WordNet 3.1, which hasn't changed since 2011. Its synsets give definitions and examples by part of speech, and the other words in a synset are the synonyms. The reader uses the "+" edition, which also has proper names (*Paris*, *Kipling*, *the Peloponnesian War*), in its JSON form: its entries list their senses in order and their irregular forms, which serve as the exception lists.
- **Built once, never fetched at runtime.** `scripts/fetch_wordnet.py` works like `scripts/fetch_pdfjs.py`:
  - it downloads the pinned release and checks it against a pinned SHA-256;
  - it converts the release into a compact, indexed SQLite file inside the `reader` package;
  - the SQLite file is gitignored;
  - the deploy step runs the script when the file is missing, as it does for PDF.js.
- **Deployed with the app, not with the Library.** The file is application data. It lives under `%LOCALAPPDATA%\LocalBookReader\app` with the code, and never in `.reader_state`. A Library backup shouldn't carry 30–60 MB of dictionary, and nothing about it is Reader State (ADR 0002).
- **Opened read-only.** The server opens it with SQLite's read-only, immutable URI flags, so the reader never writes to it. A missing or unreadable file disables lookups with a clear message. Everything else keeps working.
- **Base forms by WordNet's own morphology** ("morphy"): the release's exception lists first (*wolves → wolf*, *ran → run*), then its suffix rules for each part of speech (*books → book*, *running → run*). These are kept in the same SQLite file. The reader has its own small implementation, with no NLTK dependency.
- **Attribution.** The Dictionary view credits Open English WordNet and its licence, as CC BY 4.0 requires.

## Considered Options

- **Princeton WordNet 3.0/3.1:** the same shape of data, but frozen since 2011. Its download host has been unreliable.
- **NLTK's WordNet corpus and lemmatiser:** this brings a large dependency and its own data download for about 100 lines of morphology.
- **Wiktionary extracts:** richer, but much larger, and harder to parse into a clean shape. They are under CC BY-SA.
- **Asking the operating system** (macOS/iPadOS have "Look Up"; Windows has nothing comparable): not available on Windows, not reachable from a page, and not the same on both devices.
- **An online dictionary API:** ruled out. The reader makes no internet calls.

## Consequences

- Deploying gets one more pinned download. Like PDF.js, it happens at deploy time and never while reading.
- Tests don't download the release. They build a tiny Dictionary from a handful of sample entries with the same builder. A sample Library is built through `tests/library.py`; a sample Dictionary is built the same way.
- WordNet covers modern English only, and only well-known proper names. A word it doesn't have gets "not found", with no guess.
