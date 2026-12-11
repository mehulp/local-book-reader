# Local Book Reader

An offline Windows reader for a personal Library of PDF books on disk. It remembers where you left off in every Book and which Books were open. It keeps that Reader State beside the Library, so a backup of the Library includes it.

The reader is **PDF-only**, on purpose. EPUB support was planned for Phase 3, but it was dropped for good on 2026-12-11. EPUBs are converted to PDF outside the reader. The vocabulary is in [`GLOSSARY.md`](GLOSSARY.md), the decisions are in [`docs/adr/`](docs/adr/), and how to develop, test and deploy is in [`CLAUDE.md`](CLAUDE.md).

## Roadmap

| Phase | Theme | Status |
| ----- | ----- | ------ |
| 1 | The offline PDF reader: Shelf, Covers, Reader Tabs, exact Reading Positions, Continue Reading, the Windows launcher and deploy (#1) | Done |
| 2 | Library management: Book counts, list view, choosing the Library Root in Settings, deleting Books and setting aside duplicates by moving them, never deleting them (ADR 0006) | Done |
| 3 | Reading features: Reading Status (Not started / Reading / Finished), per-page Bookmarks and Notes | Next |
| 4 | Comic/animation pipeline: a separate tool, plus the reader's metadata export hook once its payload is known | Later |
| 5 | iPad and remote access: a background server mode and private tunnelling (such as Tailscale) | Later |

Out for good: EPUB or any other format besides PDF; cloud hosting or accounts; PDF editing; OCR.
