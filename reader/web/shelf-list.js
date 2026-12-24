// The Shelf as a list (#26): one table row per Book, with a small Cover, Title, Author,
// Categories, page count and Date modified. Clicking the Title, Author, Pages or Modified
// heading sorts by it, and clicking it again reverses the order; until then the rows keep
// the Shelf's usual order. Modified starts with the newest.
// The sort lives only as long as the page: each launch starts in the usual order. Books
// that arrive during a Scan take their place in the current sort.

import { categoriesText, coverImage, deleteButton, finishedBadge, finishedToggle, pagesText } from "./book-parts.js";

const COMPARE = {
  title: (a, b) => compareText(a.title, b.title),
  author: (a, b) => compareText(a.author, b.author),
  pages: (a, b) => a.page_count - b.page_count,
  modified: (a, b) => a.modified_at.localeCompare(b.modified_at), // one format, so it sorts as text
};
// Sorts that start descending, when first chosen.
const STARTS_DESCENDING = new Set(["modified"]);
// Rows with nothing to sort by (no Author; a page count not known, or unreadable) go
// last whichever way the column is sorted.
const UNSORTABLE = {
  title: () => false,
  author: (book) => !book.author,
  pages: (book) => book.page_count == null || book.unreadable,
  modified: () => false,
};

// Shown beside the heading; aria-sort says the same to assistive technology, so the arrow
// is hidden from it, and stays out of the heading button's name.
const ARROWS = { ascending: "▲", descending: "▼", none: "" };

export function createShelfList({ table, onOpen, onDelete, onToggleFinished }) {
  const tbody = table.tBodies[0];
  let books = [];
  let sort = null; // { key, descending } once a heading has been clicked

  for (const heading of table.querySelectorAll("th[data-sort]")) {
    heading.querySelector("button").addEventListener("click", () => {
      const key = heading.dataset.sort;
      sort = { key, descending: sort?.key === key ? !sort.descending : STARTS_DESCENDING.has(key) };
      draw();
    });
  }

  function render(next) {
    books = next;
    draw();
  }

  function draw() {
    tbody.replaceChildren(...sorted().map(row));
    for (const heading of table.querySelectorAll("th[data-sort]")) {
      const order = sort?.key === heading.dataset.sort ? (sort.descending ? "descending" : "ascending") : "none";
      heading.setAttribute("aria-sort", order);
      heading.querySelector(".sort-arrow").textContent = ARROWS[order];
    }
  }

  function sorted() {
    if (!sort) return books;
    const unsortable = UNSORTABLE[sort.key];
    const compare = COMPARE[sort.key];
    const direction = sort.descending ? -1 : 1;
    return [...books].sort(
      (a, b) =>
        unsortable(a) - unsortable(b) ||
        (unsortable(a) ? 0 : direction * compare(a, b)) ||
        compareText(a.title, b.title) ||
        compareText(a.book_id, b.book_id),
    );
  }

  function row(book) {
    const open = document.createElement("button");
    open.type = "button";
    open.className = "list-title";
    open.textContent = book.title;
    open.addEventListener("click", () => onOpen(book));
    const title = document.createElement("th");
    title.scope = "row";
    title.append(open);
    const badge = finishedBadge(book);
    if (badge) title.append(badge);

    const actions = document.createElement("td");
    actions.className = "list-actions";
    actions.append(finishedToggle(book, "finish-row", onToggleFinished), deleteButton(book, "delete-row", onDelete));

    const tr = document.createElement("tr");
    tr.dataset.bookId = book.book_id;
    if (book.unreadable) tr.className = "unreadable-book";
    tr.append(
      cell(coverImage(book, "list-cover")),
      title,
      cell(book.author ?? ""),
      cell(categoriesText(book)),
      cell(pagesText(book, { bare: true }) ?? "", "list-pages"),
      cell(modifiedText(book), "list-modified"),
      actions,
    );
    return tr;
  }

  return { render };
}

// The day, in the reader's own language and calendar; the time would only be noise.
function modifiedText(book) {
  return new Date(book.modified_at).toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}

function cell(content, className) {
  const td = document.createElement("td");
  if (className) td.className = className;
  td.append(content);
  return td;
}

function compareText(a, b) {
  return (a ?? "").localeCompare(b ?? "", undefined, { sensitivity: "base", numeric: true });
}
