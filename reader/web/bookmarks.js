// The Bookmarks panel beside the viewer (#38): the active Book's Bookmarks in page order,
// "Bookmark this page", and a jump back to any of them. It lives in our page, never inside
// PDF.js (ADR 0004); the viewer is only told which page to show.

export function createBookmarks({ toggle, panel, currentPage, goToPage }) {
  const addButton = panel.querySelector("#bookmark-page");
  const form = panel.querySelector("#bookmark-form");
  const labelInput = panel.querySelector("#bookmark-label");
  const cancelButton = panel.querySelector("#bookmark-cancel");
  const list = panel.querySelector("#bookmark-list");
  const empty = panel.querySelector("#bookmarks-empty");
  const problem = panel.querySelector("#bookmark-error");
  let book = null; // the active Reader Tab's Book; null on the Shelf
  let pendingPage = null; // the page the open form will bookmark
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
    book = next;
    shown += 1;
    toggle.hidden = book === null;
    closeForm({ refocus: false });
    showList(null); // never the last Book's Bookmarks, not even while this one's load
    if (book === null) setOpen(false);
    else if (!panel.hidden) load();
  }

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
    if (bookmarks === null) problem.textContent = "Couldn't load the Bookmarks.";
  }

  // The Bookmarks, or null for none known (still loading, or the load failed).
  function showList(bookmarks) {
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
    pendingPage = page;
    labelInput.value = `Page ${page}`;
    form.hidden = false;
    addButton.hidden = true;
    labelInput.select();
    labelInput.focus();
  }

  // Focus goes back to "Bookmark this page", so it isn't lost with the form.
  function closeForm({ refocus = true } = {}) {
    const hadFocus = form.contains(document.activeElement);
    pendingPage = null;
    form.hidden = true;
    addButton.hidden = false;
    if (refocus && hadFocus) addButton.focus();
  }

  async function saveBookmark() {
    if (book === null || pendingPage === null) return;
    const label = labelInput.value.trim();
    const bookmark = { format: "pdf", locator: { type: "page", value: pendingPage } };
    if (label) bookmark.label = label; // left blank: the server labels it by its page
    const problemSaving = await postBookmark(book, bookmark);
    if (problemSaving) {
      problem.textContent = `Couldn't save the Bookmark (${problemSaving}).`;
      return;
    }
    closeForm();
    load();
  }

  function row(bookmark) {
    const page = bookmark.locator.value;
    const jump = document.createElement("button");
    jump.type = "button";
    jump.className = "bookmark-jump";
    jump.setAttribute("aria-label", `${bookmark.label}, page ${page}`);
    jump.append(textSpan("bookmark-page", `p. ${page}`), textSpan("bookmark-label", bookmark.label));
    jump.addEventListener("click", () => goToPage(page));
    const item = document.createElement("li");
    item.append(jump);
    return item;
  }

  return { show };
}

function bookmarksUrl(book) {
  return `/api/books/${encodeURIComponent(book.book_id)}/bookmarks`;
}

async function fetchBookmarks(book) {
  try {
    const response = await fetch(bookmarksUrl(book));
    return response.ok ? (await response.json()).bookmarks : null;
  } catch {
    return null;
  }
}

// What went wrong, or null once the Bookmark is saved.
async function postBookmark(book, bookmark) {
  try {
    const response = await fetch(bookmarksUrl(book), {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bookmark),
    });
    return response.ok ? null : `HTTP ${response.status}`;
  } catch (error) {
    return error.message;
  }
}

function textSpan(className, text) {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  return span;
}
