import { watchScans } from "./library-scans.js";
import { savesSettled } from "./reading-position.js";
import { createReaderTabs, fetchTabSet } from "./reader-tabs.js";

const shelfSection = document.getElementById("shelf");
const shelfStatus = document.getElementById("shelf-status");
const categoryFilter = document.getElementById("category-filter");
const searchBox = document.getElementById("shelf-search");
const bookList = document.getElementById("books");
const continueSection = document.getElementById("continue-reading");
const continueList = document.getElementById("continue-books");
let refreshes = 0; // Continue Reading loads so far; only the latest is shown
let shelfLoads = 0; // Shelf loads so far; only the latest is shown
let categoryLoads = 0; // Category list loads so far; only the latest is shown
let searchTimer = null;
const SEARCH_PAUSE_MS = 200; // typing settles this long before the Shelf is asked again

const scans = watchScans({
  button: document.getElementById("rescan"),
  indicator: document.getElementById("scan-status"),
  onShelfChanged: reloadShelf,
});

const readerTabs = createReaderTabs({
  tabList: document.getElementById("tabs"),
  shelfTab: document.getElementById("shelf-tab"),
  shelfSection,
  readerSection: document.getElementById("reader"),
  viewers: document.getElementById("viewers"),
  unreadablePanel: document.getElementById("unreadable"),
  onShelfShown: () => {
    refreshContinueReading();
    scans.check(); // a scan may have started meanwhile, from another window
  },
});
// Closing or hiding the window must not lose the last few seconds of reading. Hiding
// saves by fetch, so a refresh of Continue Reading on coming back can wait for it;
// closing uses a beacon, the surest way out of a page that is going away.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") readerTabs.saveAll();
});
window.addEventListener("pagehide", () => readerTabs.flushAll());
categoryFilter.addEventListener("change", loadShelf);
searchBox.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadShelf, SEARCH_PAUSE_MS);
});
new Worker("/static/heartbeat-worker.js"); // keeps the server running while this page is open
// Cards become clickable only once the open tabs are known, so opening a Book can't race
// the restore and give it a second tab. Every Shelf load waits for this.
const restored = libraryAvailable().then(start);

// Resolves once the Library can be reached. Until then, the page says its drive wasn't
// found, and Retry asks again.
async function libraryAvailable() {
  const status = await fetchLibraryStatus();
  if (!status || status.available) return; // can't tell: carry on, and the Shelf says what's wrong
  const panel = document.getElementById("library-missing");
  const retry = document.getElementById("library-retry");
  const retryStatus = document.getElementById("library-retry-status");
  document.getElementById("library-root").textContent = status.library_root;
  shelfSection.hidden = true;
  panel.hidden = false;
  await new Promise((resolve) => {
    retry.addEventListener("click", async function tryAgain() {
      retry.disabled = true;
      retryStatus.textContent = "";
      const again = await fetchLibraryStatus();
      retry.disabled = false;
      if (again?.available) {
        retry.removeEventListener("click", tryAgain);
        resolve();
      } else {
        retryStatus.textContent = `Still not found (${new Date().toLocaleTimeString()}).`;
      }
    });
  });
  panel.hidden = true;
  shelfSection.hidden = false;
}

async function fetchLibraryStatus() {
  try {
    const response = await fetch("/api/library");
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

// The open tabs are restored from the whole Shelf, so it loads whole at first.
async function start() {
  shelfStatus.textContent = "Loading…";
  const refresh = ++refreshes;
  const load = ++shelfLoads;
  loadCategories();
  await scans.check(); // first, so a scan that changes the Shelf after this load reloads it
  const [books, tabSet, started] = await Promise.all([fetchBooks({}), fetchTabSet(), fetchContinueReading()]);
  if (!books) return;
  if (load === shelfLoads) renderShelf(books, {});
  if (started && refresh === refreshes) renderContinueReading(started);
  if (tabSet) {
    readerTabs.restore(tabSet.book_ids, tabSet.active, new Map(books.map((book) => [book.book_id, book])));
  }
}

// A scan found new Books, or new Covers and page counts: show the Shelf as it is now.
// Continue Reading too, as a Book replaced in place carries its Reading Position over.
// A new folder may be a new Category, so the list of them loads again first.
async function reloadShelf() {
  const refresh = ++refreshes;
  const [, started] = await Promise.all([loadCategories().then(loadShelf), fetchContinueReading()]);
  if (started && refresh === refreshes) renderContinueReading(started);
}

// The Shelf as narrowed down by the Category filter and the search box right now.
async function loadShelf() {
  clearTimeout(searchTimer);
  const load = ++shelfLoads;
  const narrowing = { category: categoryFilter.value, search: searchBox.value.trim() };
  const books = await fetchBooks(narrowing);
  await restored;
  if (books && load === shelfLoads) renderShelf(books, narrowing);
}

async function fetchBooks({ category, search }) {
  const query = new URLSearchParams();
  if (category) query.set("category", category);
  if (search) query.set("search", search);
  try {
    const response = await fetch(`/api/books${query.toString() ? `?${query}` : ""}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return (await response.json()).books;
  } catch (error) {
    shelfStatus.textContent = `Couldn't load the Shelf (${error.message}).`;
    return null;
  }
}

// Back on the Shelf: once the open Books' latest Reading Positions have reached the
// server, show what it now says. A slower, older refresh never replaces a newer one.
async function refreshContinueReading() {
  const refresh = ++refreshes;
  readerTabs.saveAll();
  await savesSettled();
  const started = await fetchContinueReading();
  if (started && refresh === refreshes) renderContinueReading(started);
}

async function fetchContinueReading() {
  try {
    const response = await fetch("/api/continue-reading");
    return response.ok ? (await response.json()).books : null;
  } catch {
    return null; // keep showing the row as it was
  }
}

function renderContinueReading(entries) {
  continueList.replaceChildren(...entries.map(continueCard));
  continueSection.hidden = entries.length === 0;
}

function continueCard(entry) {
  const cover = document.createElement("img");
  cover.className = "book-cover";
  cover.src = entry.cover_url;
  cover.alt = "";

  const button = document.createElement("button");
  button.type = "button";
  button.className = "continue-book";
  button.dataset.bookId = entry.book_id;
  button.append(cover, textSpan("book-title", entry.title), textSpan("book-place", placeIn(entry)));
  button.addEventListener("click", () => readerTabs.open(entry));

  const item = document.createElement("li");
  item.append(button);
  return item;
}

function placeIn(entry) {
  const page = entry.position.locator.value;
  return entry.page_count ? `Page ${page} of ${entry.page_count}` : `Page ${page}`;
}

function renderShelf(books, { category, search }) {
  const narrowed = Boolean(category || search);
  bookList.replaceChildren(...books.map(bookCard));
  shelfSection.classList.toggle("narrowed", narrowed);
  if (books.length > 0) shelfStatus.textContent = "";
  else if (narrowed) shelfStatus.textContent = "No Books match.";
  // While a first scan is still looking, an empty Shelf says nothing about the Library.
  else shelfStatus.textContent = scans.idle ? "No Books found in the Library." : "";
}

// Keeps the chosen Category chosen, as long as it still has Books. The options are
// rebuilt only when the list has changed: rebuilding closes the dropdown if it's open.
async function loadCategories() {
  const load = ++categoryLoads;
  let categories;
  try {
    const response = await fetch("/api/categories");
    if (!response.ok) return;
    categories = (await response.json()).categories;
  } catch {
    return; // keep the list as it was
  }
  if (load !== categoryLoads) return; // a newer list is on its way, or here already
  const listed = [...categoryFilter.options].slice(1).map((option) => option.value);
  if (listed.length === categories.length && listed.every((name, i) => name === categories[i])) return;
  const chosen = categoryFilter.value;
  const options = categories.map((name) => new Option(name, name));
  categoryFilter.replaceChildren(new Option("All Categories", ""), ...options);
  categoryFilter.value = categories.includes(chosen) ? chosen : "";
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
