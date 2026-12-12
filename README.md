# Local Book Reader

An offline Windows reader for a personal Library of PDF books on disk. It remembers where you left off in every Book and which Books were open. It keeps that Reader State beside the Library, so a backup of the Library includes it.

The reader is **PDF-only**, on purpose. EPUB support was planned for Phase 3, but it was dropped for good on 2026-12-11. EPUBs are converted to PDF outside the reader. The vocabulary is in [`GLOSSARY.md`](GLOSSARY.md), the decisions are in [`docs/adr/`](docs/adr/), and how to develop, test and deploy is in [`CLAUDE.md`](CLAUDE.md).

## Roadmap

| Phase | Theme | Status |
| ----- | ----- | ------ |
| 1 | The offline PDF reader: Shelf, Covers, Reader Tabs, exact Reading Positions, Continue Reading, the Windows launcher and deploy (#1) | Done |
| 2 | Library management: Book counts, list view, choosing the Library Root in Settings, deleting Books and setting aside duplicates by moving them, never deleting them (ADR 0006) | Done |
| 3 | Reading features: Reading Status (Not started / Reading / Finished), per-page Bookmarks and Notes (#34) | Done |
| 4 | iPad and remote access, the dictionary and quotes: a background server mode, the reader reached from an iPad through `tailscale serve` (the server stays on localhost), an offline dictionary with synonyms, and selected text quoted into a new Bookmark's Note (#45) | Next |
| 5 | Comic/animation pipeline: a separate tool, plus the reader's metadata export hook (Notes included) if that tool turns out to need one | Later |

Phases 4 and 5 swapped places on 2026-12-12, so the reader is complete end to end before the separate comic tool starts.

Out for good: EPUB or any other format besides PDF; cloud hosting or accounts of the reader's own (Tailscale is the user's own private network, not a service the reader depends on); PDF editing; OCR.
