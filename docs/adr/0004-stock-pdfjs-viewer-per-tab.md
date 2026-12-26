# Each Reader Tab hosts the stock PDF.js viewer in its own iframe

**Status (2026-12-26):** still binding. ADR 0009 adds Book Mode, a layer over this viewer that draws from its document.

We embed the prebuilt PDF.js `viewer.html` once per Reader Tab rather than building our own UI on `pdfjs-dist`'s `PDFViewer`. Find, outline, thumbnails and zoom come for free, and Phase 1 builds nothing the stock viewer doesn't already do. The reader integrates through `PDFViewerApplication.eventBus`. The viewer's own resume history (`pdfjs.history` in localStorage) is **disabled**, so `reader.db` is the only source of truth for Reading Positions. Saves are blocked until the restore finishes, so the page-1 events fired during loading can't overwrite a saved position.

## Consequences

- `PDFViewerApplication` isn't a stable public API. Every PDF.js upgrade must be checked against the hooks we use, so the PDF.js version is pinned.
- Only the active tab, plus perhaps one more, keeps a live iframe. Other tabs are torn down and rebuilt from their Reading Position, which keeps memory bounded with several large scans open.
- There is no second viewer. An epub.js iframe was once planned for Phase 3, but EPUB support was dropped (see ADR 0005's status note), so every Reader Tab hosts PDF.js.
- Phase 4 (#45) reads the viewer's text selection, from the viewer's own document, for Dictionary lookups and for quoting into a new Bookmark's Note. It finds the selection's page from the text layer's page element. Like the page-setting the Bookmarks panel does, this adds nothing to the viewer and changes nothing in it. But it is one more hook to check when PDF.js is upgraded: the text layer's markup (`.textLayer` around the text's spans, in `.page[data-page-number]`), the `webviewerloaded` hand-off, `PDFViewerApplication.pdfViewer.container`, whose scrolling closes a lookup opened beside a word (#51), and the viewer's `selectionchange`, `pointerdown`, `pointercancel` and `keydown`, which keep or forget the passage kept for a quote (#52).
