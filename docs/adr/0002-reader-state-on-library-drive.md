# Reader State lives inside the Library Root, not in AppData

`reader.db` (SQLite, WAL mode) and the cached Covers live in `<Library Root>\.reader_state\`, so reading progress is backed up and moved together with the books. All paths in the database are relative to the Library Root. The Library Root itself is named in app config at `%LOCALAPPDATA%\LocalBookReader\config.toml`, outside the Library, so a drive-letter change or a move needs one edit and no migration.

## Consequences

- If the Library Root can't be reached, there is no Reader State at all. The app shows a "Library drive not found" screen with Retry; there is no fallback copy of the database.
- The Library Root must be on a local disk (today: E:, internal NTFS). SQLite WAL doesn't work on network shares.
- The scanner must always treat `.reader_state\` as an Excluded Folder. (The one-off sort and rename scripts that organised the Library won't be run again, so they pose no risk.)
