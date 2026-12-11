# Reading Positions store a typed Locator, not a page number

**Status (2026-12-11):** still binding. EPUB support was dropped for good: the reader is PDF-only, and EPUBs are converted to PDF outside it. So in practice every Locator is `pdf` / `page`, and no `epub_cfi` row will ever be written. Keep the typed schema anyway. It costs nothing, and moving to a page column would mean a migration that gains nothing. Phase 3's Bookmarks use the same typed Locator.

Phase 1 reads only PDFs, yet a Reading Position is stored as `format` + `locator_type` + `locator_value` (for example `pdf` / `page` / `212`) rather than as a plain `page` column. Phase 3 EPUB positions (`epub_cfi`) are then a new row type and not a schema rewrite. Don't "simplify" this to a page column.
