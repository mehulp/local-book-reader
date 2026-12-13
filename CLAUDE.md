## Agent skills

### Issue tracker

GitHub Issues on `mehulp/local-book-reader`, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Scope

The reader is PDF-only, on purpose and for good. EPUB support was dropped on 2026-12-11, and EPUBs are converted to PDF outside the reader. Don't add EPUB, epub.js, CFI Locators or any other format. The typed Locator stays as it is (ADR 0005). The phase roadmap is in `README.md`.

## Development

Develop and test in WSL against generated sample libraries; never against the real library drive.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python scripts/fetch_pdfjs.py      # pinned PDF.js viewer, checksum-verified; gitignored
.venv/bin/python scripts/fetch_wordnet.py    # the Dictionary, built from pinned Open English WordNet; gitignored (tests don't need it)
.venv/bin/playwright install chromium        # once, for the browser tests
.venv/bin/pytest                             # API tests (tests/) + browser tests (tests/browser/)
LOCAL_BOOK_READER_CONFIG=/path/to/config.toml .venv/bin/python -m reader   # run the server
```

Deploy to Windows (installs or upgrades `%LOCALAPPDATA%\LocalBookReader\app` and the Start-menu shortcuts: the reader, and Background Mode's start and stop, ADR 0007; keeps `config.toml`):

```bash
py.exe "$(wslpath -w scripts/deploy.py)"   # Windows Python, from WSL; add --home/--shortcut-dir to try it elsewhere
# --start-at-logon / --no-start-at-logon: start Background Mode at logon, or stop doing so (left as is without either)
```

Tests go through two seams only: the HTTP API in process (`start_app` fixture) and the real UI in Chromium (`serve` fixture). The exceptions are the launcher and deploy step, which are tested with their Windows layer faked (`tests/test_launcher.py`, `tests/test_deploy.py`) and real servers, and the server's Windows folder picker, which `start_app` and `serve` take as a fake (`folder_picker` in `tests/conftest.py`). Build sample Libraries with `tests/library.py`; don't assert on the database.
