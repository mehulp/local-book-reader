## Agent skills

### Issue tracker

GitHub Issues on `mehulp/local-book-reader`, via the `gh` CLI. See `docs/agents/issue-tracker.md`.

### Triage labels

The five default labels: `needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: `GLOSSARY.md` and `docs/adr/` at the repo root. See `docs/agents/domain.md`.

## Development

Develop and test in WSL against generated sample libraries; never against the real library drive.

```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]'
.venv/bin/python scripts/fetch_pdfjs.py      # pinned PDF.js viewer, checksum-verified; gitignored
.venv/bin/playwright install chromium        # once, for the browser tests
.venv/bin/pytest                             # API tests (tests/) + browser tests (tests/browser/)
LOCAL_BOOK_READER_CONFIG=/path/to/config.toml .venv/bin/python -m reader   # run the server
```

Tests go through two seams only: the HTTP API in process (`start_app` fixture) and the real UI in Chromium (`serve` fixture). Build sample Libraries with `tests/library.py`; don't assert on the database.
