# Books are identified by a sampled content fingerprint, not by path

Books in the Library get renamed and moved: in bulk by one-off scripts (see the `_rename_log.csv` and `_sort_log.csv` at the Library Root), by hand, and into a `Read` subfolder once finished. A Reading Position has to survive all of that. So every piece of Reader State is keyed by a Book ID derived from the file's content: its size plus SHA-256 of its first, middle and last 1 MiB. The same scheme applies to every file, whatever its size. Each fingerprint is cached against `(relative path, size, mtime)`, so after the first scan a launch hashes nothing.

## Considered Options

- **Path as identity**: the simplest option, but every rename or re-sort would lose progress.
- **Full SHA-256 of every file**: correct, but a first scan of a library with 150 MB+ scans takes minutes. The Book ID is for identity, not integrity, so the full hash buys nothing.
- **Full SHA-256 under 250 MB, sampled above**: two schemes and two code paths, and a file's ID would depend on which side of an arbitrary threshold it falls.

## Consequences

- Byte-identical files are one Book with several Book Files, and that Book belongs to several Categories.
- A different scan or edition of the same title is a different Book. When a file is replaced in place (the same relative path, and the old Book has no other Book File), its Reading Position is carried over to the new Book ID.
- In theory, an edit that keeps the size the same and touches only the bytes that aren't sampled leaves the ID unchanged. The reader never edits PDFs, so we accept that.
