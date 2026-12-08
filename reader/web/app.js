import { configureEmbeddedViewers } from "./viewer-hook.js";

const VIEWER_URL = "/static/pdfjs/web/viewer.html";

const heading = document.getElementById("heading");
const backButton = document.getElementById("back-to-shelf");
const shelfSection = document.getElementById("shelf");
const shelfStatus = document.getElementById("shelf-status");
const bookList = document.getElementById("books");
const readerSection = document.getElementById("reader");
const viewer = document.getElementById("viewer");

configureEmbeddedViewers();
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
  bookList.replaceChildren(
    ...books.map((book) => {
      const title = document.createElement("span");
      title.className = "book-title";
      title.textContent = book.title;

      const categories = document.createElement("span");
      categories.className = "book-categories";
      categories.textContent = book.categories.join(" · ");

      const button = document.createElement("button");
      button.type = "button";
      button.className = "book";
      button.dataset.bookId = book.book_id;
      button.append(title, categories);
      button.addEventListener("click", () => openBook(book));

      const item = document.createElement("li");
      item.append(button);
      return item;
    }),
  );
}

function openBook(book) {
  viewer.src = `${VIEWER_URL}?file=${encodeURIComponent(book.content_url)}`;
  heading.textContent = book.title;
  shelfSection.hidden = true;
  readerSection.hidden = false;
  backButton.hidden = false;
}

function showShelf() {
  viewer.src = "about:blank";
  heading.textContent = "Shelf";
  readerSection.hidden = true;
  shelfSection.hidden = false;
  backButton.hidden = true;
}
