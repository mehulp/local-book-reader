# Local Book Reader

An offline reader for a personal Library of PDFs on disk. It remembers where the reader left off in every Book and which Books were open. It reads PDFs only, on purpose: EPUBs are converted to PDF outside the reader.

## Language

### Library

**Library**:
The reader's collection of **Books**, as it sits on disk under the **Library Root**.
_Avoid_: collection, catalog

**Library Root**:
The single top-level folder that holds the **Library** and its **Reader State**.
_Avoid_: base folder, books dir

**Book**:
One distinct document in the **Library**, identified by its content rather than by its file name or location. Two byte-identical **Book Files** are the same **Book**.
_Avoid_: file, document, item, title

**Book File**:
A PDF file on disk under the **Library Root** that holds a **Book**'s content. A **Book** usually has one **Book File** but may have several identical copies.
_Avoid_: copy, path, location

**Book ID**:
A **Book**'s identity, derived from its content, so moving or renaming a **Book File** keeps it unchanged.
_Avoid_: hash, fingerprint, file ID

**Missing Book**:
A **Book** that no longer has any **Book File** in the **Library**. Its **Reading Position** is kept in case the content comes back.
_Avoid_: deleted book, orphan

**Unreadable Book**:
A **Book** whose **Book File** exists but can't be opened, for example because it is encrypted or corrupt. It still appears on the **Shelf**.
_Avoid_: broken file, error book

**Title**:
A **Book**'s display name, read from its **Book File**'s name and not from PDF metadata.
_Avoid_: name, filename

**Author**:
The person or people credited in a **Book File**'s name, when the name follows the `Title - Author` convention. Some **Books** have none.
_Avoid_: writer, creator

**Category**:
The top-level folder under the **Library Root** that a **Book File** sits in, such as Fiction or Non-fiction, unless it is an **Excluded Folder**. A **Book** belongs to the **Category** of every **Book File** it has. **Book Files** directly in the **Library Root** are **Uncategorized**. Deeper folders are not **Categories**.
_Avoid_: genre, collection, tag, shelf, subcategory

**Excluded Folder**:
A folder under the **Library Root** whose contents are not part of the **Library**, such as "Misc - not books", the folder holding the **Reader State**, or the Deleted and Duplicates folders the reader moves rejected **Book Files** into.
_Avoid_: ignored folder, hidden folder

**Read Folder**:
A folder named Read, in any case and at any depth under the **Library Root**, such as `Fiction/Read`. A **Book** with a **Book File** in one starts out **Finished** (it is *seeded*), unless the reader has already marked or unmarked it. A Read Folder is still part of the **Library**, and a top-level one is still a **Category**.
_Avoid_: finished folder, done folder

**Shelf**:
The browsable view of every **Book** in the **Library** that is not a **Missing Book**. It can be filtered by **Category** and by **Reading Status**, and searched by **Title**, **Author** and folder.
_Avoid_: home, grid, library view

**Cover**:
A small image of a **Book**'s first page, shown on the **Shelf**.
_Avoid_: thumbnail, preview

**Scan**:
A pass over the **Library Root** that brings the **Shelf** up to date with the **Book Files** on disk. One runs in the background at every launch, and another on a Rescan, never two at once. A file still being written is left for a later **Scan**.
_Avoid_: sync, index, refresh

### Reading

**Reading Position**:
The exact spot where the reader left off in a **Book**: its **Locator** plus the zoom mode and the scroll offset within the page.
_Avoid_: progress, bookmark, last page, location

**Locator**:
The address in a **Reading Position**: a page number. It is stored with its type (`pdf` / `page`), so it is not a bare page number (ADR 0005).
_Avoid_: pointer, anchor

**Continue Reading**:
The row of **Books** the reader has actually started (their **Reading Position** has moved past the first page) and not **Finished**, most recently read first, pinned above the **Shelf**.
_Avoid_: recents, history

**Reading Status**:
Where the reader stands with a **Book** as a whole: Not started, Reading (started, as for **Continue Reading**) or **Finished**. Only **Finished** is set by hand; the other two are worked out.
_Avoid_: progress, state, tag

**Finished**:
The **Reading Status** of a **Book** the reader has marked as read. It stays until the reader unmarks it, whatever more is read, and unmarking keeps the **Reading Position**.
_Avoid_: done, completed (the **Shelf** labels a **Finished** **Book** "Read", as the reader's old `Read` folders did)

**Bookmark**:
A page in a **Book** that the reader has saved, with a short label (by default "Page N") and maybe a **Note**, to jump back to from the **Reader Tab**. Its address is a **Locator**, like a **Reading Position**'s, and it belongs to the **Book**, so it survives moves, renames and a **Missing Book**.
_Avoid_: favourite, pin, marker

**Note**:
The plain text on a **Bookmark**: what struck the reader on that page, as long as they need (up to 20,000 characters), kept as written, with no formatting. It is optional, not a separate kind of thing: a **Bookmark** without one has an empty **Note**. Deleting a **Bookmark** that has a **Note** deletes the **Note** too, so the reader is asked first; one without is deleted at once. A new **Bookmark**'s **Note** can open with a *quote* of the text selected in the viewer. Once saved, a quote is ordinary **Note** text.
_Avoid_: annotation, comment, highlight

**Reader Tab**:
One **Book** open inside the reader window. A **Book** is open in at most one **Reader Tab**, and the set of open **Reader Tabs** comes back on the next launch.
_Avoid_: window, session, pane

**Document Mode**:
The way of reading a **Book** in the PDF.js viewer: pages to scroll, zoom, search and select from. Every **Reader Tab** opens in it.
_Avoid_: normal mode, viewer mode, scroll mode

**Book Mode**:
The way of reading a **Book** as a physical one: pages that fill the window and turn with a curl and a sound, with no text selection (ADR 0009).
_Avoid_: flip mode, flipbook, immersive mode

**Spread**:
The one or two pages **Book Mode** shows at once. With two, the first page stands alone on the right, as a cover does, and then pages pair as 2–3, 4–5.
_Avoid_: opening, double page

**Reader State**:
Everything the reader remembers about reading activity (**Reading Positions**, open **Reader Tabs**), kept beside the **Library** so it is backed up with it.
_Avoid_: settings, profile, cache

**Dictionary**:
The offline English word data (Open English WordNet) deployed with the app, and the lookup that shows a word's definitions and synonyms while reading. It is not part of the **Reader State** and makes no internet calls (ADR 0008).
_Avoid_: glossary, thesaurus, lookup service

### Running the reader

**Background Mode**:
The reader's server running with no reader window and no heartbeat shutdown, until it is stopped from its Start-menu shortcut or by a deploy (ADR 0007).
_Avoid_: service, daemon, headless mode

**Remote Access**:
Using the reader from another device, such as an iPad, through `tailscale serve` and a name listed in `allowed_hosts`. The server itself stays on localhost (ADR 0007).
_Avoid_: remote mode, sharing, cloud access
