import { keepReadingPosition } from "./reading-position.js";
import { configureEmbeddedViewers } from "./viewer-hook.js";

const VIEWER_URL = "/static/pdfjs/web/viewer.html";

const heading = document.getElementById("heading");
const backButton = document.getElementById("back-to-shelf");
const shelfSection = document.getElementById("shelf");
const shelfStatus = document.getElementById("shelf-status");
const bookList = document.getElementById("books");
const readerSection = document.getElementById("reader");
const viewer = document.getElementById("viewer");
const unreadablePanel = document.getElementById("unreadable");

let openBookInViewer = null; // the Book the viewer is showing
let readingPosition = null; // keeps that Book's Reading Position saved

configureEmbeddedViewers(document, (viewerWindow) => {
  if (viewerWindow !== viewer.contentWindow || !openBookInViewer) return;
  readingPosition = keepReadingPosition(viewerWindow, openBookInViewer.position_url);
});
// Closing or hiding the window must not lose the last few seconds of reading.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") readingPosition?.flush();
});
window.addEventListener("pagehide", () => readingPosition?.flush());
backButton.addEventListener("click", showShelf);
loadShelf();

async function loadShelf() {
  shelfStatus.textContent = "Loading…";
  try {
    const response = await fetch("/api/books");
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const { books } = await response.json();
    renderShelf(books);
    shelfStatus.textContent = books.length === 0 ? "No Books found in the Library." : "";
  } catch (error) {
    shelfStatus.textContent = `Couldn't load the Shelf (${error.message}).`;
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
  button.addEventListener("click", () => openBook(book));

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

function closeViewer() {
  readingPosition?.stop();
  readingPosition = null;
  openBookInViewer = null;
  viewer.src = "about:blank";
}

function openBook(book) {
  closeViewer();
  if (book.unreadable) {
    viewer.hidden = true;
    unreadablePanel.hidden = false;
  } else {
    openBookInViewer = book;
    viewer.src = `${VIEWER_URL}?file=${encodeURIComponent(book.content_url)}`;
    viewer.hidden = false;
    unreadablePanel.hidden = true;
  }
  heading.textContent = book.title;
  shelfSection.hidden = true;
  readerSection.hidden = false;
  backButton.hidden = false;
}

function showShelf() {
  closeViewer();
  heading.textContent = "Shelf";
  readerSection.hidden = true;
  shelfSection.hidden = false;
  backButton.hidden = true;
}
