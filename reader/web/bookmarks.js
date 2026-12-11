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

  toggle.addEventListener("click", () => setOpen(panel.hidden));
  addButton.addEventListener("click", startBookmark);
  cancelButton.addEventListener("click", closeForm);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    saveBookmark();
  });

  // The active tab changed: its Book's Bookmarks, or nothing for the Shelf or a Book that
  // can't be opened.
  function show(next) {
    book = next && !next.unreadable ? next : null;
    toggle.hidden = book === null;
    closeForm();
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
    const shown = book;
    const marks = await fetchBookmarks(shown);
    if (load !== loads || shown !== book) return; // a newer list is on its way
    if (marks === null) {
      problem.textContent = "Couldn't load the Bookmarks.";
      return;
    }
    problem.textContent = "";
    list.replaceChildren(...marks.map(row));
    empty.hidden = marks.length > 0;
  }

  async function startBookmark() {
    problem.textContent = "";
    const page = await currentPage();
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

  function closeForm() {
    pendingPage = null;
    form.hidden = true;
    addButton.hidden = false;
  }

  async function saveBookmark() {
    if (book === null || pendingPage === null) return;
    const label = labelInput.value.trim();
    const body = { format: "pdf", locator: { type: "page", value: pendingPage } };
    if (label) body.label = label; // left blank: the server labels it by its page
    try {
      const response = await fetch(`/api/books/${encodeURIComponent(book.book_id)}/bookmarks`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
    } catch (error) {
      problem.textContent = `Couldn't save the Bookmark (${error.message}).`;
      return;
    }
    closeForm();
    load();
  }

  function row(mark) {
    const page = mark.locator.value;
    const jump = document.createElement("button");
    jump.type = "button";
    jump.className = "bookmark-jump";
    jump.setAttribute("aria-label", `${mark.label}, page ${page}`);
    jump.append(textSpan("bookmark-page", `p. ${page}`), textSpan("bookmark-label", mark.label));
    jump.addEventListener("click", () => goToPage(page));
    const item = document.createElement("li");
    item.append(jump);
    return item;
  }

  return { show };
}

async function fetchBookmarks(book) {
  try {
    const response = await fetch(`/api/books/${encodeURIComponent(book.book_id)}/bookmarks`);
    return response.ok ? (await response.json()).bookmarks : null;
  } catch {
    return null;
  }
}

function textSpan(className, text) {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  return span;
}
