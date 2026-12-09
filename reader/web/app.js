import { createReaderTabs, fetchTabSet } from "./reader-tabs.js";

const shelfStatus = document.getElementById("shelf-status");
const bookList = document.getElementById("books");

const readerTabs = createReaderTabs({
  tabList: document.getElementById("tabs"),
  shelfTab: document.getElementById("shelf-tab"),
  shelfSection: document.getElementById("shelf"),
  readerSection: document.getElementById("reader"),
  viewers: document.getElementById("viewers"),
  unreadablePanel: document.getElementById("unreadable"),
});
// Closing or hiding the window must not lose the last few seconds of reading.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") readerTabs.flushAll();
});
window.addEventListener("pagehide", () => readerTabs.flushAll());
start();

async function start() {
  const [books, tabSet] = await Promise.all([loadShelf(), fetchTabSet()]);
  if (books) {
    readerTabs.restore(tabSet.book_ids, tabSet.active, new Map(books.map((book) => [book.book_id, book])));
  }
}

async function loadShelf() {
  shelfStatus.textContent = "Loading…";
  try {
    const response = await fetch("/api/books");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const { books } = await response.json();
    renderShelf(books);
    shelfStatus.textContent = books.length === 0 ? "No Books found in the Library." : "";
    return books;
  } catch (error) {
    shelfStatus.textContent = `Couldn't load the Shelf (${error.message}).`;
    return null;
  }
}

function renderShelf(books) {
  bookList.replaceChildren(...books.map(bookCard));
}

function bookCard(book) {
  const cover = document.createElement("img");
  cover.className = "book-cover";
  cover.src = book.cover_url;
  cover.alt = ""; // the Title and Author next to it say what it is
  cover.loading = "lazy";

  const pages = pagesText(book);
  const details = document.createElement("span");
  details.className = "book-details";
  details.append(
    textSpan("book-title", book.title),
    ...(book.author ? [textSpan("book-author", book.author)] : []),
    ...(pages ? [textSpan("book-pages", pages)] : []),
    textSpan("book-categories", book.categories.join(" · ")),
  );

  const button = document.createElement("button");
  button.type = "button";
  button.className = book.unreadable ? "book unreadable-book" : "book";
  button.dataset.bookId = book.book_id;
  button.append(cover, details);
  button.addEventListener("click", () => readerTabs.open(book));

  const item = document.createElement("li");
  item.append(button);
  return item;
}

function textSpan(className, text) {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  return span;
}

// Nothing when the page count isn't known yet (the Book couldn't be inspected so far).
function pagesText(book) {
  if (book.unreadable) return "Can't be opened";
  if (book.page_count == null) return null;
  return book.page_count === 1 ? "1 page" : `${book.page_count} pages`;
}
