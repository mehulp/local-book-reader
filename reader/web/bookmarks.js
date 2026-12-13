// The Bookmarks panel beside the viewer (#38, #39): the active Book's Bookmarks in page
// order, each with the first line of its Note; "Bookmark this page"; a jump back to any of
// them; and editing or deleting one. It lives in our page, never inside PDF.js (ADR 0004);
// the viewer is only told which page to show.
//
// What is typed into the form isn't lost by a slip: an edit stays open while the list
// reloads or the panel is closed, waits for the reader's return to its Book's tab, and
// is discarded for another one only when the reader says so.
//
// With a passage selected in the viewer (#52), "Bookmark this page" bookmarks the page it
// starts on instead, and its Note opens with the passage quoted, ready for a thought.

const NOTE_LIMIT = 20000; // characters in a Note, as the server allows

export function createBookmarks({ toggle, panel, deleteDialog, discardDialog, currentPage, selectedPassage, goToPage }) {
  const addButton = panel.querySelector("#bookmark-page");
  const form = panel.querySelector("#bookmark-form");
  const labelInput = panel.querySelector("#bookmark-label");
  const noteInput = panel.querySelector("#bookmark-note");
  const saveButton = panel.querySelector("#bookmark-save");
  const cancelButton = panel.querySelector("#bookmark-cancel");
  const list = panel.querySelector("#bookmark-list");
  const empty = panel.querySelector("#bookmarks-empty");
  const problem = panel.querySelector("#bookmark-error");
  const deleteDialogNote = deleteDialog.querySelector("#bookmark-delete-note");
  let book = null; // the active Reader Tab's Book; null on the Shelf
  // What the open form saves: { page } for a new Bookmark, { bookmark } for an edit; null
  // while the form is closed.
  let target = null;
  let openedWith = null; // the label and Note the form opened with
  let formSession = 0; // bumped as the form opens or closes; a save from an earlier one is late
  const leftOpen = new Map(); // Book ID → { target, label, note }: forms left in other tabs
  let loads = 0; // list loads so far; only the latest is shown
  let shown = 0; // Books shown so far; a page asked for under an earlier one is dropped

  toggle.addEventListener("click", () => setOpen(panel.hidden));
  addButton.addEventListener("click", startBookmark);
  cancelButton.addEventListener("click", () => closeForm());
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    saveBookmark();
  });

  // The active tab changed: its Book's Bookmarks, or nothing for the Shelf or a Book that
  // can't be opened. The same Book again (its tab clicked once more) keeps the panel as it is.
  function show(next) {
    next = next && !next.unreadable ? next : null;
    if (next === book) return;
    if (book && target) {
      leftOpen.set(book.book_id, { target, label: labelInput.value, note: noteInput.value });
    }
    closeForm({ refocus: false });
    book = next;
    shown += 1;
    toggle.hidden = book === null;
    showList(null); // never the last Book's Bookmarks, not even while this one's load
    if (book === null) setOpen(false);
    else if (!panel.hidden) load();
  }

  // Closing the panel only hides it: an open form is still there when it opens again.
  function setOpen(open) {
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
    if (bookmarks === null) {
      problem.textContent = "Couldn't load the Bookmarks.";
      return;
    }
    const left = leftOpen.get(book.book_id);
    leftOpen.delete(book.book_id);
    if (left && !target) reopen(left);
  }

  // The Bookmarks, or null for none known (still loading, or the load failed). A form
  // editing one of them moves to its new row; if the Bookmark has gone, so does the form.
  function showList(bookmarks) {
    addButton.after(form); // out of the rows being replaced
    list.replaceChildren(...(bookmarks ?? []).map(row));
    empty.hidden = bookmarks === null || bookmarks.length > 0;
    problem.textContent = "";
    if (!target?.bookmark || bookmarks === null) return;
    const item = rowOf(target.bookmark);
    if (item) placeInRow(item);
    else closeForm({ refocus: false });
  }

  async function startBookmark() {
    problem.textContent = "";
    const asked = shown;
    const passage = selectedPassage();
    const page = passage ? passage.page : await currentPage();
    if (asked !== shown) return; // another tab came up meanwhile: this page isn't its Book's
    if (page === null) {
      problem.textContent = "The page isn't known yet: try again once the Book has opened.";
      return;
    }
    if (target) return; // a form opened meanwhile
    const quote = passage ? quoted(passage.text) : "";
    openForm({ page }, `Page ${page}`, quote);
    if (quote) {
      noteInput.focus();
      noteInput.setSelectionRange(quote.length, quote.length);
      noteInput.scrollTop = noteInput.scrollHeight;
    } else {
      labelInput.select();
      labelInput.focus();
    }
  }

  // Edit in place: the form takes the row's place until it is saved or cancelled.
  async function startEdit(bookmark) {
    problem.textContent = "";
    if (target?.bookmark?.bookmark_id === bookmark.bookmark_id) {
      noteInput.focus();
      return;
    }
    if (formChanged() && !(await confirmWith(discardDialog))) return;
    closeForm({ refocus: false });
    const item = rowOf(bookmark);
    if (!item) return; // gone while the reader was asked
    openForm({ bookmark }, bookmark.label, bookmark.note);
    placeInRow(item);
    noteInput.focus();
  }

  // A form left open in this Book's tab, as the reader left it.
  function reopen({ target: left, label, note }) {
    const item = left.bookmark ? rowOf(left.bookmark) : null;
    if (left.bookmark && !item) return; // deleted meanwhile
    openForm(left, label, note);
    if (item) placeInRow(item);
  }

  function openForm(what, label, note) {
    target = what;
    openedWith = { label, note };
    formSession += 1;
    labelInput.value = label;
    noteInput.value = note;
    saveButton.disabled = false;
    form.hidden = false;
    addButton.hidden = true;
    addButton.after(form);
  }

  function placeInRow(item) {
    for (const child of item.children) child.hidden = true;
    item.append(form);
  }

  function formChanged() {
    return target !== null && (labelInput.value !== openedWith.label || noteInput.value !== openedWith.note);
  }

  // The form goes home, under "Bookmark this page", and focus with it so it isn't lost:
  // to the edited row's Edit button, or to "Bookmark this page".
  function closeForm({ refocus = true } = {}) {
    const hadFocus = form.contains(document.activeElement);
    const edited = target?.bookmark;
    target = null;
    formSession += 1;
    form.hidden = true;
    addButton.hidden = false;
    addButton.after(form);
    for (const child of list.querySelectorAll("li > [hidden]")) child.hidden = false;
    if (!refocus || !hadFocus) return;
    ((edited && rowOf(edited)?.querySelector(".bookmark-edit")) ?? addButton).focus();
  }

  async function saveBookmark() {
    if (book === null || target === null) return;
    const saving = { book, target, session: formSession };
    const label = labelInput.value.trim() || null; // left blank: the server labels it by its page
    const note = noteInput.value;
    const { bookmark } = target;
    saveButton.disabled = true; // one save per form
    const problemSaving = bookmark
      ? await send("PUT", bookmarkUrl(book, bookmark), { label, note })
      : await send("POST", bookmarksUrl(book), { format: "pdf", locator: { type: "page", value: target.page }, label, note });
    if (saving.session !== formSession) {
      // The form closed or moved on meanwhile: don't touch it, and don't save it again.
      if (!problemSaving && leftOpen.get(saving.book.book_id)?.target === saving.target) {
        leftOpen.delete(saving.book.book_id);
      }
      if (!problemSaving && saving.book === book) load();
      return;
    }
    saveButton.disabled = false;
    if (problemSaving) {
      problem.textContent = `Couldn't save the Bookmark (${problemSaving}).`;
      return;
    }
    closeForm({ refocus: !bookmark });
    await load();
    if (bookmark) rowOf(bookmark)?.querySelector(".bookmark-edit").focus();
  }

  // A Bookmark with a Note asks first, so a slip can't lose what was written.
  async function askToDelete(bookmark) {
    if (bookmark.note.trim()) {
      deleteDialogNote.textContent = bookmark.note;
      if (!(await confirmWith(deleteDialog))) return;
    }
    deleteBookmark(bookmark);
  }

  // The form, if it is editing this Bookmark, closes only once it is deleted.
  async function deleteBookmark(bookmark) {
    problem.textContent = "";
    const problemDeleting = await send("DELETE", bookmarkUrl(book, bookmark));
    if (problemDeleting) {
      problem.textContent = `Couldn't delete the Bookmark (${problemDeleting}).`;
      return;
    }
    await load();
    if (!target) addButton.focus();
  }

  function rowOf(bookmark) {
    return list.querySelector(`li[data-bookmark-id="${bookmark.bookmark_id}"]`);
  }

  function row(bookmark) {
    const page = bookmark.locator.value;
    const jump = document.createElement("button");
    jump.type = "button";
    jump.className = "bookmark-jump";
    const noteLine = firstLine(bookmark.note);
    jump.setAttribute("aria-label", `${bookmark.label}, page ${page}${noteLine ? `: ${noteLine}` : ""}`);
    const text = document.createElement("span");
    text.className = "bookmark-text";
    text.append(textSpan("bookmark-label", bookmark.label));
    if (noteLine) text.append(textSpan("bookmark-note", noteLine));
    jump.append(textSpan("bookmark-page", `p. ${page}`), text);
    jump.addEventListener("click", () => goToPage(page));

    const item = document.createElement("li");
    item.dataset.bookmarkId = String(bookmark.bookmark_id);
    const edit = actionButton("Edit", `Edit ${bookmark.label}`, "bookmark-edit");
    edit.addEventListener("click", () => startEdit(bookmark));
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

// A passage as a new Note opens with it: “in quotes”, its line breaks and runs of spaces
// each one space, then a blank line. One too long for a Note is cut at a space, and ends
// with …”. Hyphens at line ends stay: there's no telling a split word from a hyphenated one.
function quoted(text) {
  const passage = text.replace(/\s+/g, " ").trim();
  if (!passage) return "";
  const whole = `“${passage}”\n\n`;
  if (whole.length <= NOTE_LIMIT) return whole;
  const room = NOTE_LIMIT - "“…”\n\n".length;
  const space = passage.lastIndexOf(" ", room);
  let cut = passage.slice(0, space > 0 ? space : room);
  if (/[\uD800-\uDBFF]$/.test(cut)) cut = cut.slice(0, -1); // not half a character
  return `“${cut}…”\n\n`;
}

// The first line of a Note with anything on it, as the row shows it.
function firstLine(note) {
  return note.split(/\r?\n/).find((line) => line.trim())?.trim() ?? "";
}

// Show a confirmation dialog (a <form method="dialog">); true if the reader confirmed.
function confirmWith(dialog) {
  return new Promise((resolve) => {
    dialog.returnValue = "";
    dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), { once: true });
    dialog.showModal();
  });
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
