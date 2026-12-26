// The Reader Tabs: several Books open in one window, with the Shelf always the first tab.
//
// At most two viewers are live: the active tab's and the most recently used other one
// (ADR 0004). The rest are discarded, flushing their Reading Position, and rebuilt from
// it when activated. A live viewer in the background is simply hidden: it keeps its
// place, sends no saves, and refits to the window when shown again. Coming back to a
// Book, by its tab or to the window, catches it up with another device (#61). Each tab has
// its own mode, Document Mode or Book Mode (ADR 0009), for as long as the app is open.

import { deferred } from "./deferred.js";
import { keepReadingPosition, savesSettled } from "./reading-position.js";
import { keepSelectedPassage } from "./selected-passage.js";
import { configureEmbeddedViewers } from "./viewer-hook.js";
import { stamped } from "./writer.js";

const VIEWER_URL = "/static/pdfjs/web/viewer.html";
const TABS_URL = "/api/reader-tabs";
const LIVE_VIEWERS = 2;

// `onShelfShown()` runs when the reader goes to the Shelf, and `onActiveChanged(book)`
// whenever the active tab changes, with its Book, or null for the Shelf.
// `onViewerLoaded(viewerWindow, iframe)` runs as each tab's viewer starts, and may give back
// a watcher of it, whose `stop()` is called when that viewer goes.
export function createReaderTabs({
  tabList,
  shelfTab,
  shelfSection,
  readerSection,
  viewers,
  unreadablePanel,
  onShelfShown = () => {},
  onActiveChanged = () => {},
  onViewerLoaded = () => null,
  bookMode,
  onModeChanged = () => {},
}) {
  const tabs = []; // in strip order: { book, item, button, iframe, keeper, passageKeeper, watcher }
  let active = null; // the active tab; null when the Shelf is showing
  let recent = []; // tabs, most recently active first
  let away = []; // open Books that are Missing: no tab shown, but kept in the saved set

  configureEmbeddedViewers(document, (viewerWindow) => {
    const tab = tabs.find((candidate) => candidate.iframe?.contentWindow === viewerWindow);
    if (!tab) return;
    tab.keeper?.stop(); // the viewer reloaded in its iframe: flush what the old one had
    tab.keeper = keepReadingPosition(viewerWindow, tab.book.position_url);
    tab.keeperMade.resolve();
    tab.passageKeeper?.stop();
    tab.passageKeeper = keepSelectedPassage(viewerWindow);
    tab.watcher?.stop(); // it was watching the old viewer
    tab.watcher = onViewerLoaded(viewerWindow, tab.iframe);
    if (tab === active && tab.inBookMode) showBookMode(tab); // over the reloaded viewer
    // Coming back to the window by clicking straight into the viewer focuses only it.
    viewerWindow.addEventListener("focus", catchUp);
  });
  window.addEventListener("resize", showActiveTab); // turning an iPad changes the strip's width

  shelfTab.addEventListener("click", () => {
    // Already on the Shelf: nothing changes, so nothing to save. This also keeps a click
    // during launch, before the tabs are restored, from saving an empty set over them.
    if (active !== null) activate(null);
  });

  // Show the Book's tab, adding one if it isn't open yet.
  function open(book) {
    activate(tabFor(book.book_id) ?? addTab(book));
  }

  // Bring back a saved tab set; only the active tab's viewer loads. A Book that is
  // Missing gets no tab but stays in the saved set, so its tab comes back with its file.
  // Nothing is saved here: only the reader's own actions change the saved set.
  function restore(bookIds, activeBookId, booksById) {
    for (const bookId of bookIds) {
      const book = booksById.get(bookId);
      if (book) addTab(book);
      else away.push(bookId);
    }
    activate(tabFor(activeBookId) ?? null, { save: false });
  }

  // The Book is gone from the Library for good, not just Missing (it was moved out): its
  // tab closes, and it leaves the saved set.
  function close(bookId) {
    away = away.filter((other) => other !== bookId);
    const tab = tabFor(bookId);
    if (tab) closeTab(tab);
    else save();
  }

  function showShelf() {
    if (active !== null) activate(null);
  }

  // The window is going away: send every live viewer's latest Reading Position by beacon.
  function flushAll() {
    for (const tab of tabs) tab.keeper?.flush();
  }

  // Coming back to the window: the active tab's Book catches up with another device.
  function catchUp() {
    active?.keeper?.catchUp();
  }

  // Send every live viewer's latest Reading Position now; see savesSettled().
  function saveAll() {
    for (const tab of tabs) tab.keeper?.save();
  }

  // The pages of the active tab's Book being read: the one the viewer is on, once it has
  // restored its place, or those Book Mode shows, left first. Null on the Shelf, for an
  // Unreadable Book, or if the viewer has gone.
  async function currentPages() {
    if (active?.inBookMode) return bookMode.pagesShowing();
    const keeper = await keeperOf(active);
    const page = (await keeper?.currentPage()) ?? null;
    return page === null ? null : [page];
  }

  // The passage last selected in the active tab's viewer, as { text, page }; null for none.
  function selectedPassage() {
    if (active?.inBookMode) return null; // nothing is selected or quoted there (ADR 0009)
    return active?.passageKeeper?.passage() ?? null;
  }

  // Jump the active tab's viewer to a page (a Bookmark), once it has restored its place.
  async function goToPage(number) {
    if (active?.inBookMode) return bookMode.goToPage(number);
    const keeper = await keeperOf(active);
    await keeper?.goToPage(number);
  }

  // A tab's viewer is made a moment after its iframe: wait for it.
  async function keeperOf(tab) {
    if (!tab?.iframe) return null;
    const iframe = tab.iframe;
    await tab.keeperMade.promise;
    return tab.iframe === iframe ? tab.keeper : null;
  }

  function tabFor(bookId) {
    return tabs.find((tab) => tab.book.book_id === bookId);
  }

  function addTab(book) {
    const button = document.createElement("button");
    button.type = "button";
    button.setAttribute("role", "tab");
    button.className = "tab";
    button.textContent = book.title;
    button.title = book.title;

    const close = document.createElement("button");
    close.type = "button";
    close.className = "close-tab";
    close.textContent = "×";
    close.setAttribute("aria-label", `Close ${book.title}`);

    const item = document.createElement("span");
    item.className = "reader-tab";
    item.setAttribute("role", "presentation");
    item.append(button, close);
    tabList.append(item);

    const tab = { book, item, button, iframe: null, keeper: null, passageKeeper: null, watcher: null, inBookMode: false };
    button.addEventListener("click", () => activate(tab));
    close.addEventListener("click", () => closeTab(tab));
    tabs.push(tab);
    return tab;
  }

  function activate(tab, { save: saveTabs = true } = {}) {
    if (tab !== active) for (const other of tabs) other.passageKeeper?.forget(); // a switch ends a quote
    const previous = active;
    if (tab !== previous) bookMode.close(); // while its viewer still has a size
    active = tab;
    if (tab) recent = [tab, ...recent.filter((other) => other !== tab)];
    if (tab && !tab.book.unreadable && !tab.iframe) loadViewer(tab);
    else if (tab !== previous) tab?.keeper?.catchUp(); // a live viewer, shown again

    shelfTab.setAttribute("aria-selected", String(tab === null));
    for (const other of tabs) {
      other.button.setAttribute("aria-selected", String(other === tab));
      if (other.iframe) other.iframe.hidden = other !== tab;
    }
    shelfSection.hidden = tab !== null;
    readerSection.hidden = tab === null;
    unreadablePanel.hidden = !tab?.book.unreadable;
    // The window's title too: the launcher knows the window by it (reader/launcher.py).
    document.title = tab ? `${tab.book.title} · Local Book Reader` : "Local Book Reader";
    onActiveChanged(tab?.book ?? null);
    onModeChanged(tab?.inBookMode ?? false);
    if (tab !== previous && tab?.inBookMode) showBookMode(tab);
    showActiveTab(); // after the Book's buttons are shown, as they can narrow the strip

    for (const extra of recent.filter((other) => other.iframe).slice(LIVE_VIEWERS)) discard(extra);
    if (saveTabs) save();
    if (tab === null && saveTabs) onShelfShown();
  }

  // The strip scrolls when its tabs don't all fit: keep the active one in sight (#63).
  function showActiveTab() {
    (active?.item ?? shelfTab).scrollIntoView({ block: "nearest", inline: "nearest" });
  }

  function closeTab(tab) {
    const index = tabs.indexOf(tab);
    if (tab === active) bookMode.close();
    discard(tab);
    tab.item.remove();
    tabs.splice(index, 1);
    recent = recent.filter((other) => other !== tab);
    if (tab === active) activate(tabs[index] ?? tabs[index - 1] ?? null);
    else save();
  }

  function loadViewer(tab) {
    tab.keeperMade = deferred(); // the viewer sets up its keeper once it has loaded
    const iframe = document.createElement("iframe");
    iframe.className = "viewer";
    iframe.title = `${tab.book.title}: viewer`;
    iframe.src = `${VIEWER_URL}?file=${encodeURIComponent(tab.book.content_url)}`;
    tab.iframe = iframe;
    viewers.append(iframe);
  }

  // Switch the active tab between Document Mode and Book Mode.
  function toggleBookMode() {
    if (!active || active.book.unreadable) return;
    active.inBookMode = !active.inBookMode;
    active.passageKeeper?.forget(); // a change of mode ends a quote
    onModeChanged(active.inBookMode);
    if (active.inBookMode) bookMode.unlockSound(); // still inside the click that asked
    if (active.inBookMode) showBookMode(active);
    else bookMode.close();
  }

  // Once the tab's viewer has restored its place, if the tab still wants it by then.
  async function showBookMode(tab) {
    const keeper = await keeperOf(tab);
    const stillAsked = () => active === tab && tab.inBookMode && tab.keeper === keeper;
    if (keeper && stillAsked()) await bookMode.open(keeper, tab.iframe, stillAsked);
  }

  function discard(tab) {
    tab.keeper?.stop(); // flushes its Reading Position
    tab.keeper = null;
    tab.passageKeeper?.stop();
    tab.passageKeeper = null;
    tab.watcher?.stop();
    tab.watcher = null;
    tab.iframe?.remove();
    tab.iframe = null;
  }

  // The whole set on every change; the server keeps the latest from this writer. It goes
  // after the Reading Position saves already sent: a closed tab's last save must reach
  // the server while the Book is still in the set, so it can count as started.
  function save() {
    const body = stamped({
      book_ids: [...tabs.map((tab) => tab.book.book_id), ...away],
      active: active?.book.book_id ?? null,
    });
    savesSettled()
      .then(() =>
        fetch(TABS_URL, { method: "PUT", headers: { "Content-Type": "application/json" }, body, keepalive: true }),
      )
      .catch(() => {}); // the next change saves the whole set again
  }

  return { open, restore, close, showShelf, flushAll, saveAll, catchUp, currentPages, selectedPassage, goToPage, toggleBookMode };
}

// The saved tab set, or null if it couldn't be read: then no tabs are restored, and the
// saved set is left alone until the reader changes the tabs.
export async function fetchTabSet() {
  try {
    const response = await fetch(TABS_URL);
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}
