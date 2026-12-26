import { watchScans } from "./library-scans.js";
import { savesSettled } from "./reading-position.js";
import { createScanNotice } from "./scan-notice.js";
import { libraryAvailable, reopenWhenBack, watchServer } from "./server-watch.js";
import { createReaderTabs, fetchTabSet } from "./reader-tabs.js";
import { createMoves } from "./moves.js";
import { createDuplicates } from "./duplicates.js";
import { createShelfList } from "./shelf-list.js";
import { createSettings } from "./settings.js";
import { categoriesText, coverImage, deleteButton, finishedBadge, finishedToggle, pagesText } from "./book-parts.js";
import { fetchReadingStatus, setFinished } from "./reading-status.js";
import { createBookmarks } from "./bookmarks.js";
import { createBookMode } from "./book-mode.js";
import { createDictionary } from "./dictionary.js";
import { watchSelectedWord } from "./selected-word.js";

const shelfSection = document.getElementById("shelf");
const shelfStatus = document.getElementById("shelf-status");
const shelfCount = document.getElementById("shelf-count");
const categoryFilter = document.getElementById("category-filter");
const statusFilter = document.getElementById("status-filter");
const searchBox = document.getElementById("shelf-search");
const bookList = document.getElementById("books");
const bookTable = document.getElementById("book-table");
const viewButtons = { cards: document.getElementById("view-cards"), list: document.getElementById("view-list") };
const VIEW_KEY = "local-book-reader.shelf-view"; // the chosen view, in the Edge profile (#26)
const STATUS_KEY = "local-book-reader.status-filter"; // the chosen Reading Status, likewise (#36)
const continueSection = document.getElementById("continue-reading");
const continueList = document.getElementById("continue-books");
const deleteBookButton = document.getElementById("delete-book");
const finishedBookButton = document.getElementById("finished-book");
const bookModeButton = document.getElementById("book-mode-toggle");
let activeFinished = null; // whether the active Reader Tab's Book is Finished; null: not known yet
let statusLoads = 0; // its Reading Status loads so far; only the latest is shown
let refreshes = 0; // Continue Reading loads so far; only the latest is shown
let shelfLoads = 0; // Shelf loads so far; only the latest is shown
let categoryLoads = 0; // Category list loads so far; only the latest is shown
let searchTimer = null;
const SEARCH_PAUSE_MS = 200; // typing settles this long before the Shelf is asked again

const scanNotice = createScanNotice({
  element: document.getElementById("scan-notice"),
  heading: document.getElementById("scan-notice-heading"),
  list: document.getElementById("scan-notice-books"),
  closeButton: document.getElementById("scan-notice-close"),
});

const scans = watchScans({
  button: document.getElementById("rescan"),
  indicator: document.getElementById("scan-status"),
  onShelfChanged: reloadShelf,
  onRescanned: (titles) => scanNotice.show(titles),
});

const bookMode = createBookMode({
  element: document.getElementById("book-mode"),
  onLeave: () => readerTabs.toggleBookMode(),
});

const readerTabs = createReaderTabs({
  bookMode,
  onModeChanged: (inBookMode) => {
    bookModeButton.setAttribute("aria-pressed", String(inBookMode));
    if (!inBookMode) bookMode.leaveFullScreen();
  },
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
  onActiveChanged: (book) => {
    activeBook = book;
    deleteBookButton.hidden = book === null;
    finishedBookButton.hidden = book === null;
    bookModeButton.hidden = book === null || book.unreadable;
    showFinishedButton();
    bookmarks.show(book);
    dictionary.show(book);
  },
  // A word chosen in the viewer is looked up beside it, in our page (#51).
  onViewerLoaded: (viewerWindow, iframe) => {
    const touch = matchMedia("(pointer: coarse)").matches;
    return watchSelectedWord(viewerWindow, iframe, {
      touch,
      onWord: (word, where) => dictionary.lookUpWord(word, where, { touch }),
      onBackInViewer: () => dictionary.close(),
      onWordLeft: () => dictionary.closeBesideWord(),
    });
  },
});
const bookmarks = createBookmarks({
  toggle: document.getElementById("bookmarks-toggle"),
  panel: document.getElementById("bookmarks-panel"),
  deleteDialog: document.getElementById("bookmark-delete-dialog"),
  discardDialog: document.getElementById("bookmark-discard-dialog"),
  currentPages: () => readerTabs.currentPages(),
  selectedPassage: () => readerTabs.selectedPassage(),
  goToPage: (number) => readerTabs.goToPage(number),
});
const dictionary = createDictionary({
  toggle: document.getElementById("dictionary-toggle"),
  popover: document.getElementById("dictionary"),
});
let activeBook = null; // the active Reader Tab's Book; null on the Shelf

// A Book moved out leaves the Shelf at once, and its tab closes. Moved back, it returns.
const moves = createMoves({
  onMoved: (move) => {
    readerTabs.close(move.book_id);
    readerTabs.showShelf();
    reloadShelf();
    duplicates.refresh();
  },
  onMovedBack: () => {
    reloadShelf();
    duplicates.refresh();
  },
  beforeCarryOver: async (bookId) => {
    readerTabs.close(bookId); // its last save goes first
    await savesSettled();
  },
});
const duplicates = createDuplicates({ moves, openBook: (book) => readerTabs.open(book) });
bookModeButton.addEventListener("click", () => readerTabs.toggleBookMode());
deleteBookButton.addEventListener("click", () => activeBook && moves.askToDelete(activeBook));
finishedBookButton.addEventListener(
  "click",
  () => activeBook && activeFinished !== null && markFinished(activeBook, !activeFinished),
);

// The top bar's toggle asks the server, so it is right for a restored tab before the Shelf
// loads, for a Book missing from a narrowed Shelf, and for a tab still showing a Book whose
// file was replaced. It can't be used until the answer is in.
async function showFinishedButton() {
  const load = ++statusLoads;
  activeFinished = null;
  finishedBookButton.disabled = true;
  if (!activeBook) return;
  const status = await fetchReadingStatus(activeBook.book_id);
  if (load !== statusLoads || status === null) return;
  activeFinished = status === "finished";
  finishedBookButton.textContent = activeFinished ? "Mark as not Finished" : "Mark as Finished";
  finishedBookButton.disabled = false;
}

// From the Reader Tab, a card, a list row or a Continue Reading card. The Shelf and
// Continue Reading load again, so badges, toggles and the row all say what's true now.
async function markFinished(book, finished) {
  try {
    await setFinished(book.book_id, finished);
  } catch (error) {
    shelfStatus.textContent = `Couldn't mark ${book.title} (${error.message}).`;
    return;
  }
  showFinishedButton();
  reloadShelf();
}

// Cards or a list: a display preference, so kept in the browser, not the Reader State.
const shelfList = createShelfList({
  table: bookTable,
  onOpen: (book) => readerTabs.open(book),
  onDelete: (book) => moves.askToDelete(book),
  onToggleFinished: markFinished,
});
for (const [view, button] of Object.entries(viewButtons)) {
  button.addEventListener("click", () => {
    showView(view);
    try {
      localStorage.setItem(VIEW_KEY, view);
    } catch {
      // storage turned off: the view lasts as long as the page
    }
  });
}
showView(savedView());

// The Reading Status filter: remembered like the view, as it says how to browse the Shelf.
statusFilter.value = savedStatus();
// Narrowed from the start, so Continue Reading never shows while the narrowed Shelf loads.
shelfSection.classList.toggle("narrowed", statusFilter.value !== "");
statusFilter.addEventListener("change", () => {
  try {
    localStorage.setItem(STATUS_KEY, statusFilter.value);
  } catch {
    // storage turned off: the choice lasts as long as the page
  }
  loadShelf();
});

function savedStatus() {
  try {
    const saved = localStorage.getItem(STATUS_KEY) ?? "";
    return [...statusFilter.options].some((option) => option.value === saved) ? saved : "";
  } catch {
    return "";
  }
}

function savedView() {
  try {
    return localStorage.getItem(VIEW_KEY) === "list" ? "list" : "cards";
  } catch {
    return "cards";
  }
}

function showView(view) {
  bookList.hidden = view !== "cards";
  bookTable.hidden = view !== "list";
  for (const [name, button] of Object.entries(viewButtons)) button.setAttribute("aria-pressed", String(name === view));
}
// Closing or hiding the window must not lose the last few seconds of reading. Hiding
// saves by fetch, so a refresh of Continue Reading on coming back can wait for it;
// closing uses a beacon, the surest way out of a page that is going away.
// Coming back to the window, shown or focused again, the open Book catches up with a
// place saved on another device meanwhile.
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden") readerTabs.saveAll();
  else readerTabs.catchUp();
});
window.addEventListener("focus", () => readerTabs.catchUp());
window.addEventListener("pagehide", () => readerTabs.flushAll());
categoryFilter.addEventListener("change", loadShelf);
searchBox.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadShelf, SEARCH_PAUSE_MS);
});
const settings = createSettings();
document.getElementById("settings").addEventListener("click", settings.open);
document.getElementById("library-choose").addEventListener("click", settings.open);
let libraryOpened = false; // once true, a Library found gone means a fresh start once it's back
watchServer({ onLibraryLost: () => libraryOpened && reopenWhenBack() });
// Cards become clickable only once the open tabs are known, so opening a Book can't race
// the restore and give it a second tab. Every Shelf load waits for this.
const restored = libraryAvailable().then(start);

// The open tabs are restored from the whole Shelf, so it loads whole at first.
async function start() {
  libraryOpened = true;
  shelfStatus.textContent = "Loading…";
  const refresh = ++refreshes;
  const load = ++shelfLoads;
  loadCategories();
  await scans.check(); // first, so a scan that changes the Shelf after this load reloads it
  const [shelf, tabSet, started] = await Promise.all([fetchBooks({}), fetchTabSet(), fetchContinueReading()]);
  if (!shelf) return;
  // A remembered Reading Status narrows the Shelf from the start; the whole one is still
  // what the tabs are restored from.
  if (statusFilter.value) loadShelf();
  else if (load === shelfLoads) renderShelf(shelf, {});
  if (started && refresh === refreshes) renderContinueReading(started);
  if (tabSet) {
    readerTabs.restore(tabSet.book_ids, tabSet.active, new Map(shelf.books.map((book) => [book.book_id, book])));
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

// The Shelf as narrowed down by the Category filter, the search box and the Reading
// Status filter right now.
async function loadShelf() {
  clearTimeout(searchTimer);
  const load = ++shelfLoads;
  const narrowing = { category: categoryFilter.value, search: searchBox.value.trim(), status: statusFilter.value };
  const shelf = await fetchBooks(narrowing);
  await restored;
  if (shelf && load === shelfLoads) renderShelf(shelf, narrowing);
}

async function fetchBooks({ category, search, status }) {
  const query = new URLSearchParams();
  if (category) query.set("category", category);
  if (search) query.set("search", search);
  if (status) query.set("status", status);
  try {
    const response = await fetch(`/api/books${query.toString() ? `?${query}` : ""}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json(); // the Books, and how many the whole Shelf holds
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
  item.className = "continue-item";
  item.append(button, finishedToggle(entry, "finish-continue", markFinished));
  return item;
}

function placeIn(entry) {
  const page = entry.position.locator.value;
  return entry.page_count ? `Page ${page} of ${entry.page_count}` : `Page ${page}`;
}

function renderShelf({ books, total }, { category, search, status }) {
  // An empty Library isn't narrowed, whatever is chosen: a remembered Reading Status
  // mustn't say "No Books match." of a Library that has none, or is still being scanned.
  const narrowed = total > 0 && Boolean(category || search || status);
  bookList.replaceChildren(...books.map(bookCard));
  shelfList.render(books);
  shelfCount.textContent = narrowed ? `${books.length} of ${booksText(total)}` : booksText(total);
  shelfCount.hidden = total === 0;
  shelfSection.classList.toggle("narrowed", narrowed);
  if (books.length > 0) shelfStatus.textContent = "";
  else if (narrowed) shelfStatus.textContent = "No Books match.";
  // While a first scan is still looking, an empty Shelf says nothing about the Library.
  else shelfStatus.textContent = scans.idle ? "No Books found in the Library." : "";
}

function booksText(count) {
  return count === 1 ? "1 Book" : `${count} Books`;
}

// Keeps the chosen Category chosen, as long as it still has Books. The options are
// rebuilt only when the Categories have changed, and only their counts are updated when
// those are all that changed: rebuilding closes the dropdown if it's open, and during a
// Scan the counts change all the time.
async function loadCategories() {
  const load = ++categoryLoads;
  let listing;
  try {
    const response = await fetch("/api/categories");
    if (!response.ok) return;
    listing = await response.json();
  } catch {
    return; // keep the list as it was
  }
  if (load !== categoryLoads) return; // a newer list is on its way, or here already
  const entries = [{ name: "", label: "All Categories", count: listing.total }].concat(
    listing.categories.map(({ name, count }) => ({ name, label: name, count })),
  );
  const options = [...categoryFilter.options];
  if (options.length !== entries.length || options.some((option, i) => option.value !== entries[i].name)) {
    const chosen = categoryFilter.value;
    categoryFilter.replaceChildren(...entries.map(({ name }) => new Option("", name)));
    categoryFilter.value = entries.some(({ name }) => name === chosen) ? chosen : "";
  }
  [...categoryFilter.options].forEach((option, i) => {
    const text = `${entries[i].label} (${entries[i].count})`;
    if (option.text !== text) option.text = text;
  });
}

function bookCard(book) {
  const cover = coverImage(book, "book-cover");
  const pages = pagesText(book);
  const badge = finishedBadge(book);
  const details = document.createElement("span");
  details.className = "book-details";
  details.append(
    textSpan("book-title", book.title),
    ...(badge ? [badge] : []),
    ...(book.author ? [textSpan("book-author", book.author)] : []),
    ...(pages ? [textSpan("book-pages", pages)] : []),
    textSpan("book-categories", categoriesText(book)),
  );

  const button = document.createElement("button");
  button.type = "button";
  button.className = book.unreadable ? "book unreadable-book" : "book";
  button.dataset.bookId = book.book_id;
  button.append(cover, details);
  button.addEventListener("click", () => readerTabs.open(book));

  const actions = document.createElement("div");
  actions.className = "card-actions";
  actions.append(
    finishedToggle(book, "finish-card", markFinished),
    deleteButton(book, "delete-card", (chosen) => moves.askToDelete(chosen)),
  );

  const item = document.createElement("li");
  item.className = "shelf-book";
  item.append(button, actions);
  return item;
}

function textSpan(className, text) {
  const span = document.createElement("span");
  span.className = className;
  span.textContent = text;
  return span;
}

