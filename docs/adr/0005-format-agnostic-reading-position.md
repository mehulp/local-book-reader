# Reading Positions store a typed Locator, not a page number

Phase 1 reads only PDFs, yet a Reading Position is stored as `format` + `locator_type` + `locator_value` (for example `pdf` / `page` / `212`) rather than as a plain `page` column. Phase 2 EPUB positions (`epub_cfi`) are then a new row type and not a schema rewrite. Don't "simplify" this to a page column.
