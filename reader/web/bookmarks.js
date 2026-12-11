// The Bookmarks panel beside the viewer (#38, #39): the active Book's Bookmarks in page
// order, each with the first line of its Note; "Bookmark this page"; a jump back to any of
// them; and editing or deleting one. It lives in our page, never inside PDF.js (ADR 0004);
// the viewer is only told which page to show.

export function createBookmarks({ toggle, panel, deleteDialog, currentPage, goToPage }) {
  const addButton = panel.querySelector("#bookmark-page");
  const form = panel.querySelector("#bookmark-form");
  const labelInput = panel.querySelector("#bookmark-label");
  const noteInput = panel.querySelector("#bookmark-note");
  const cancelButton = panel.querySelector("#bookmark-cancel");
  const list = panel.querySelector("#bookmark-list");
  const empty = panel.querySelector("#bookmarks-empty");
  const problem = panel.querySelector("#bookmark-error");
  const deletedNote = deleteDialog.querySelector("#bookmark-delete-note");
  let book = null; // the active Reader Tab's Book; null on the Shelf
  // What the open form saves: { page } for a new Bookmark, { bookmark, item } for an edit.
  let editing = null;
  let deleting = null; // the Bookmark the open delete dialog asks about
  let loads = 0; // list loads so far; only the latest is shown
  let shown = 0; // Books shown so far; a page asked for under an earlier one is dropped

  toggle.addEventListener("click", () => setOpen(panel.hidden));
  addButton.addEventListener("click", startBookmark);
  cancelButton.addEventListener("click", () => closeForm());
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    saveBookmark();
  });
  deleteDialog.querySelector("#bookmark-delete-cancel").addEventListener("click", () => deleteDialog.close());
  deleteDialog.querySelector("#bookmark-delete-confirm").addEventListener("click", () => {
    const bookmark = deleting;
    deleteDialog.close();
    if (bookmark) deleteBookmark(bookmark);
  });
  deleteDialog.addEventListener("close", () => {
    deleting = null;
  });

  // The active tab changed: its Book's Bookmarks, or nothing for the Shelf or a Book that
  // can't be opened. The same Book again (its tab clicked once more) keeps the panel as it is.
  function show(next) {
    next = next && !next.unreadable ? next : null;
    if (next === book) return;
    book = next;
    shown += 1;
    toggle.hidden = book === null;
    closeForm({ refocus: false });
    showList(null); // never the last Book's Bookmarks, not even while this one's load
    if (book === null) setOpen(false);
    else if (!panel.hidden) load();
  }

  function setOpen(open) {
    if (!open) closeForm({ refocus: false });
    panel.hidden = !open;
    toggle.setAttribute("aria-expanded", String(open));
    document.body.classList.toggle("bookmarks-open", open);
    if (open) load();
  }

  async function load() {
    const load = ++loads;
    const loading = book;
    const bookmarks = await fetchBookmarks(loading);
    if (load !== loads || loading !== book) return; // a newer list is on its way
    showList(bookmarks);
    if (bookmarks === null) problem.textContent = "Couldn't load the Bookmarks.";
  }

  // The Bookmarks, or null for none known (still loading, or the load failed).
  function showList(bookmarks) {
    if (list.contains(form)) closeForm({ refocus: false }); // its row is going
    list.replaceChildren(...(bookmarks ?? []).map(row));
    empty.hidden = bookmarks === null || bookmarks.length > 0;
    problem.textContent = "";
  }

  async function startBookmark() {
    problem.textContent = "";
    const asked = shown;
    const page = await currentPage();
    if (asked !== shown) return; // another tab came up meanwhile: this page isn't its Book's
    if (page === null) {
      problem.textContent = "The page isn't known yet: try again once the Book has opened.";
      return;
    }
    openForm({ page }, `Page ${page}`, "");
    addButton.after(form);
    labelInput.select();
    labelInput.focus();
  }

  // Edit in place: the form takes the row's place until it is saved or cancelled.
  function startEdit(bookmark, item) {
    problem.textContent = "";
    if (editing) closeForm({ refocus: false });
    openForm({ bookmark, item }, bookmark.label, bookmark.note);
    for (const child of item.children) child.hidden = true;
    item.append(form);
    noteInput.focus();
  }

  function openForm(what, label, note) {
    editing = what;
    labelInput.value = label;
    noteInput.value = note;
    form.hidden = false;
    addButton.hidden = true;
  }

  // The form goes home, under "Bookmark this page", and focus with it so it isn't lost:
  // to the edited row's Edit button, or to "Bookmark this page".
  function closeForm({ refocus = true } = {}) {
    const hadFocus = form.contains(document.activeElement);
    const item = editing?.item;
    editing = null;
    form.hidden = true;
    addButton.hidden = false;
    addButton.after(form);
    if (item) for (const child of item.children) child.hidden = false;
    if (!refocus || !hadFocus) return;
    (item?.querySelector(".bookmark-edit") ?? addButton).focus();
  }

  async function saveBookmark() {
    if (book === null || editing === null) return;
    const label = labelInput.value.trim();
    const change = { note: noteInput.value };
    if (label) change.label = label; // left blank: the server labels it by its page
    const { bookmark } = editing;
    const problemSaving = bookmark
      ? await send("PUT", bookmarkUrl(book, bookmark), change)
      : await send("POST", bookmarksUrl(book), { format: "pdf", locator: { type: "page", value: editing.page }, ...change });
    if (problemSaving) {
      problem.textContent = `Couldn't save the Bookmark (${problemSaving}).`;
      return;
    }
    closeForm({ refocus: !bookmark });
    await load();
    if (bookmark) rowOf(bookmark)?.querySelector(".bookmark-edit").focus();
  }

  // A Bookmark with a Note asks first, so a slip can't lose what was written.
  function askToDelete(bookmark) {
    if (!bookmark.note) {
      deleteBookmark(bookmark);
      return;
    }
    deleting = bookmark;
    deletedNote.textContent = bookmark.note;
    deleteDialog.showModal();
  }

  async function deleteBookmark(bookmark) {
    problem.textContent = "";
    if (editing?.bookmark?.bookmark_id === bookmark.bookmark_id) closeForm({ refocus: false });
    const problemDeleting = await send("DELETE", bookmarkUrl(book, bookmark));
    if (problemDeleting) {
      problem.textContent = `Couldn't delete the Bookmark (${problemDeleting}).`;
      return;
    }
    await load();
    addButton.focus();
  }

  function rowOf(bookmark) {
    return list.querySelector(`li[data-bookmark-id="${bookmark.bookmark_id}"]`);
  }

  function row(bookmark) {
    const page = bookmark.locator.value;
    const jump = document.createElement("button");
    jump.type = "button";
    jump.className = "bookmark-jump";
    jump.setAttribute("aria-label", `${bookmark.label}, page ${page}`);
    const text = document.createElement("span");
    text.className = "bookmark-text";
    text.append(textSpan("bookmark-label", bookmark.label));
    if (bookmark.note) text.append(textSpan("bookmark-note", bookmark.note.split("\n", 1)[0]));
    jump.append(textSpan("bookmark-page", `p. ${page}`), text);
    jump.addEventListener("click", () => goToPage(page));

    const item = document.createElement("li");
    item.dataset.bookmarkId = String(bookmark.bookmark_id);
    const edit = actionButton("Edit", `Edit ${bookmark.label}`, "bookmark-edit");
    edit.addEventListener("click", () => startEdit(bookmark, item));
    const remove = actionButton("Delete", `Delete ${bookmark.label}`, "bookmark-delete");
    remove.addEventListener("click", () => askToDelete(bookmark));
    const actions = document.createElement("span");
    actions.className = "bookmark-actions";
    actions.append(edit, remove);
    item.append(jump, actions);
    return item;
  }

  return { show };
}

function bookmarksUrl(book) {
  return `/api/books/${encodeURIComponent(book.book_id)}/bookmarks`;
}

function bookmarkUrl(book, bookmark) {
  return `${bookmarksUrl(book)}/${encodeURIComponent(bookmark.bookmark_id)}`;
}

async function fetchBookmarks(book) {
  try {
    const response = await fetch(bookmarksUrl(book));
    return response.ok ? (await response.json()).bookmarks : null;
  } catch {
    return null;
  }
}

// What went wrong, or null once the server has made the change.
async function send(method, url, body) {
  try {
    const response = await fetch(url, {
      method,
      headers: body ? { "Content-Type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined,
    });
    return response.ok ? null : `HTTP ${response.status}`;
  } catch (error) {
    return error.message;
  }
}

function actionButton(text, name, className) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = `link-button ${className}`;
  button.textContent = text;
  button.setAttribute("aria-label", name);
  return button;
}

function textSpan(className, text) {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  return span;
}
