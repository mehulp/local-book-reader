# The reader changes Book Files only by moving them inside the Library Root, never by deleting them

Until Phase 2 the reader changed nothing under the Library Root except its own Reader State. Deleting a Book (#24) and setting aside an unwanted copy from a set of duplicates (#23) change that. Both work the same way: the Book File is renamed into a folder under the Library Root that isn't part of the Library, `Deleted\` for a deleted Book and `Duplicates\` for an unwanted copy, and the reader goes no further. Nothing is ever hard-deleted or sent to the Recycle Bin. I empty those two folders myself, in Explorer, when I choose to.

## Rules

1. **Move, never delete.** Both ends of a move are under the Library Root, so a move is a rename on one volume and not a copy plus a delete. It happens completely or not at all. A missing drive, or a file locked by another program, leaves the Book File where it was, with a message that says why.
2. **Where moved Book Files go.** `<Library Root>\Deleted\` and `<Library Root>\Duplicates\`, each created the first time it's needed. Both are flat: a Book File goes in under its file name alone, without its folders (`Fiction\Kim - Rudyard Kipling.pdf` → `Deleted\Kim - Rudyard Kipling.pdf`).
3. **Both are always Excluded Folders.** The scanner skips them as it skips `.reader_state` (ADR 0002), whatever `excluded_folders` in `config.toml` says. A moved Book File never comes back onto the Shelf by accident.
4. **Never overwrite.** If the name is already taken in `Deleted\` or `Duplicates\`, the reader adds ` (1)`, ` (2)` and so on before the extension and takes the first free name (`Kim - Rudyard Kipling (1).pdf`).
5. **Strictly inside the Library Root.** Before every move, both the source and the target are resolved, following links and junctions. Each must lie strictly inside the Library Root, and neither may be the Library Root itself or anything in `.reader_state`. The source of a delete or set-aside must be a Book File the Library knows. The source of an Undo must be in `Deleted\` or `Duplicates\`. If any check fails, the reader refuses and moves nothing.
6. **Confirm with exact paths.** Before moving anything, the reader lists every Book File it will move, from and to, as paths relative to the Library Root (`Fiction/Kim - Rudyard Kipling.pdf → Deleted/Kim - Rudyard Kipling.pdf`). It moves them only after I confirm.
7. **Reader State is never purged.** A Book whose Book Files have all been moved is a Missing Book. It keeps its Reading Position, like any other Missing Book. It leaves the Shelf and Continue Reading at once, without waiting for a Scan, and its open Reader Tab closes.
8. **Undo moves it back.** Each move is recorded in the Reader State: the Book ID, where the file came from, where it went, and when. Undo renames the Book File back to its original relative path and recreates the folder if it's gone, so the Book returns with its Reading Position. Undo never overwrites either: if something already sits at the original path, Undo refuses and says so. Undo is offered for as long as the Book File is still where it was moved to. After I empty the folder there is nothing to undo.

## Considered Options

- **The Windows Recycle Bin** (#24 as first filed): files can be restored, but only from Explorer. The reader couldn't offer Undo or see what's in the bin. Its behaviour depends on the drive and the bin's size limit, and a file too big for the bin is deleted for good. It also needs a Windows shell call that tests in WSL can't exercise.
- **Hard deletion**: one wrong click and the file is gone.
- **A folder outside the Library Root** (on C:, say): a move across volumes is a copy plus a delete, which a drive dropping out halfway can leave half-done. The files wouldn't travel or be backed up with the Library either.
- **The existing "Misc - not books" folder**: it would mix Books I've rejected with files that were never Books. Two named folders also say why each file is there.
- **Keeping each Book File's folders inside `Deleted\`**: Undo doesn't need them, because the record holds the original path. A flat folder is easier to look through and empty.

## Consequences

- The reader now writes under the Library Root outside `.reader_state`. All such writes go through one place that enforces the rules above.
- In any Library, a top-level folder already named `Deleted` or `Duplicates` stops being a Category. Check the real Library for these names before shipping (WSL can't always read E:).
- Rejected Book Files keep using space on the Library drive, and are backed up with it, until I empty the folders.
- Python's `os.rename` refuses an existing target on Windows but silently replaces it on Linux, where the tests run. So the move must check for a clash itself and fail when the target exists on both platforms, and the tests must cover a clash.
