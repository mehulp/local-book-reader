// The Shelf as a list (#26): one table row per Book, with a small Cover, Title, Author,
// Categories and page count. Clicking the Title, Author or Pages heading sorts by it, and
// clicking it again reverses the order; until then the rows keep the Shelf's usual order.
// The sort lives only as long as the page: each launch starts in the usual order. Books
// that arrive during a Scan take their place in the current sort.

const COMPARE = {
  title: (a, b) => text(a.title, b.title),
  author: (a, b) => text(a.author, b.author),
  pages: (a, b) => a.page_count - b.page_count,
};
// Rows with nothing to sort by (no Author; a page count not known, or unreadable) go
// last whichever way the column is sorted.
const MISSING = {
  title: () => false,
  author: (book) => !book.author,
  pages: (book) => book.page_count == null || book.unreadable,
};

// Shown beside the heading; aria-sort says the same to assistive technology, so the arrow
// is hidden from it, and stays out of the heading button's name.
const ARROWS = { ascending: "▲", descending: "▼", none: "" };

export function createShelfList({ table, onOpen, onDelete }) {
  const rows = table.tBodies[0];
  let books = [];
  let sort = null; // { key, descending } once a heading has been clicked

  for (const heading of table.querySelectorAll("th[data-sort]")) {
    heading.querySelector("button").addEventListener("click", () => {
      const key = heading.dataset.sort;
      sort = { key, descending: sort?.key === key && !sort.descending };
      draw();
    });
  }

  function render(next) {
    books = next;
    draw();
  }

  function draw() {
    rows.replaceChildren(...sorted().map(row));
    for (const heading of table.querySelectorAll("th[data-sort]")) {
      const order = sort?.key === heading.dataset.sort ? (sort.descending ? "descending" : "ascending") : "none";
      heading.setAttribute("aria-sort", order);
      heading.querySelector(".sort-arrow").textContent = ARROWS[order];
    }
  }

  function sorted() {
    if (!sort) return books;
    const missing = MISSING[sort.key];
    const compare = COMPARE[sort.key];
    const direction = sort.descending ? -1 : 1;
    return [...books].sort(
      (a, b) =>
        missing(a) - missing(b) ||
        (missing(a) ? 0 : direction * compare(a, b)) ||
        text(a.title, b.title) ||
        text(a.book_id, b.book_id),
    );
  }

  function row(book) {
    const cover = document.createElement("img");
    cover.className = "list-cover";
    cover.src = book.cover_url;
    cover.alt = "";
    cover.loading = "lazy";

    const open = document.createElement("button");
    open.type = "button";
    open.className = "list-title";
    open.textContent = book.title;
    open.addEventListener("click", () => onOpen(book));
    const title = document.createElement("th");
    title.scope = "row";
    title.append(open);

    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "delete-row";
    remove.textContent = "Delete";
    remove.setAttribute("aria-label", `Delete ${book.title}`);
    remove.addEventListener("click", () => onDelete(book));

    const tr = document.createElement("tr");
    tr.dataset.bookId = book.book_id;
    if (book.unreadable) tr.className = "unreadable-book";
    tr.append(
      cell(cover),
      title,
      cell(book.author ?? ""),
      cell(book.categories.join(" · ")),
      cell(pages(book), "list-pages"),
      cell(remove),
    );
    return tr;
  }

  return { render };
}

function cell(content, className) {
  const td = document.createElement("td");
  if (className) td.className = className;
  td.append(content);
  return td;
}

function pages(book) {
  if (book.unreadable) return "Can't be opened";
  return book.page_count == null ? "" : String(book.page_count);
}

function text(a, b) {
  return (a ?? "").localeCompare(b ?? "", undefined, { sensitivity: "base", numeric: true });
}
