// Keeps one open Book's Reading Position in step with its PDF.js viewer (ADR 0004, 0005).
//
// 1. Once the viewer has set up its first view, restore the saved page, zoom mode and
//    offset within the page.
// 2. Only then start watching, so the page-1 view the viewer shows while it loads can
//    never overwrite the saved place.
// 3. Save only what changed, at most once every 2 s, and flush at once when asked
//    (window hidden or closing, Book closed).
// 4. Once the viewer has been open a minute, the next flush goes out even if nothing
//    moved: a save that late tells the server the Book is started (see positions.py).
//    It says it didn't move, so it never replaces a place another device saved (#61).
// 5. Asking for the page being read, or jumping to a page (a Bookmark, #38), waits for
//    the restore too; a jump is then saved like any other move.
// 6. Coming back to the Book (catchUp) moves it to a place another device has saved
//    since, as reopening it would. Catching up isn't saved: it isn't a move (#61).
// 7. While Book Mode covers the viewer (ADR 0009), the page it turns to is the position,
//    not what the viewer measures: near the end, a small zoom can't scroll to that page.

import { deferred } from "./deferred.js";
import { WRITER, stamped } from "./writer.js";

const SAVE_INTERVAL_MS = 2000;
const STARTED_AFTER_MS = 60_000; // as the server's STARTED_AFTER
const SETTLE_TIMEOUT_MS = 3000; // a save that never answers can't hold everything up
// A refit to a resized window keeps the place only to within a PDF point or so: less
// than this, as a share of the page, isn't a move, so a refit is never saved over
// another device's place (#61).
const REFIT_SLACK = 0.005;
const ZOOM_MODES = ["page-width", "page-fit", "page-actual", "auto"];
const SCROLL_VERTICAL = 0; // PDF.js ScrollMode.VERTICAL
const SPREAD_NONE = 0; // PDF.js SpreadMode.NONE

// Saves sent by fetch and not answered yet.
const inFlight = new Set();

// Settles once every save sent so far has reached the server (or failed), so what the
// server then reports, such as Continue Reading, includes them; or after a few seconds,
// whichever is first.
export function savesSettled() {
  return Promise.race([Promise.allSettled([...inFlight]), delay(SETTLE_TIMEOUT_MS)]);
}

export function keepReadingPosition(viewerWindow, positionUrl) {
  // Once this window's own saves are in, such as the one closing the Book just sent, the
  // server's copy is the latest, whichever device saved it.
  const saved = savesSettled().then(() => fetchPosition(positionUrl));
  const app = viewerWindow.PDFViewerApplication;
  let book = null; // the PDF this keeper is for; the viewer can be made to open others
  let stopped = false;
  let lastKnown = null; // what was restored or last measured; a save goes out when this changes
  let unsent = null;
  let lastSentAt = -Infinity;
  let timer = null;
  const openedAt = Date.now();
  let sentAfterAMinute = false;
  let shownSave = null; // the save this viewer last restored or caught up with
  let catchingUp = null; // the catch-up under way, if any
  let holding = null; // while Book Mode is over the viewer: { onMoved, turnedTo }
  // Where the viewer rests when it couldn't get to the position in lastKnown, such as a
  // last page at a small zoom: lastKnown stands until the viewer moves on from there.
  let parked = null;
  let scrollTarget = null; // the page last asked of scrollToPage
  const restored = deferred(); // settles once the saved place is restored

  app.initializedPromise.then(() => {
    app.eventBus.on("documentinit", restoreThenWatch, { once: true });
  });

  async function restoreThenWatch() {
    book = app.pdfDocument;
    const fromServer = await saved;
    await whenShown(app.pdfViewer.container);
    if (stopped || app.pdfDocument !== book) return;
    const number = fromServer && clampPage(app.pdfViewer, fromServer.locator.value);
    if (number) await loadPage(app, number);
    if (stopped || app.pdfDocument !== book) return;
    if (fromServer) restore(app.pdfViewer, number, fromServer);
    shownSave = saveOf(fromServer);
    arrive(number, fromServer);
    app.eventBus.on("updateviewarea", onViewChanged);
    restored.resolve();
  }

  // This keeper's Book is still open in its viewer.
  function stillShowing() {
    return !stopped && app.pdfDocument === book;
  }

  function onViewChanged() {
    if (app.pdfDocument !== book) {
      // Another PDF was opened inside the viewer: its pages aren't this Book's.
      app.eventBus.off("updateviewarea", onViewChanged);
      return;
    }
    if (holding) return; // Book Mode says where we are
    const now = measure(app.pdfViewer);
    if (!now || samePosition(now, lastKnown) || isParked(now)) return;
    parked = null;
    moveTo(now);
  }

  function isParked(position) {
    return parked !== null && position !== null && samePosition(position, parked);
  }

  // The viewer has been sent to a saved place: that place is the position, even where the
  // viewer couldn't scroll as far as its page. Its own report of it isn't a move.
  function arrive(number, saved) {
    const here = measure(app.pdfViewer);
    const short = saved && here && here.locator.value !== number;
    parked = short ? here : null;
    lastKnown = short ? { ...here, locator: { type: "page", value: number }, scroll_ratio: saved.scroll_ratio } : here;
  }

  function moveTo(position) {
    lastKnown = position;
    unsent = position;
    const wait = lastSentAt + SAVE_INTERVAL_MS - Date.now();
    if (wait <= 0) send();
    else timer ??= setTimeout(send, wait);
  }

  function send({ closing = false } = {}) {
    clearTimeout(timer);
    timer = null;
    const aMinuteIn = Date.now() - openedAt >= STARTED_AFTER_MS;
    const moved = unsent !== null;
    if (!moved && aMinuteIn && !sentAfterAMinute && lastKnown) unsent = lastKnown;
    if (!unsent) return;
    if (aMinuteIn) sentAfterAMinute = true;
    const body = stamped({ ...unsent, moved });
    unsent = null;
    lastSentAt = Date.now();
    if (closing) {
      navigator.sendBeacon(positionUrl, body); // sent as text/plain; the server reads JSON
    } else {
      const request = fetch(positionUrl, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body,
        keepalive: true, // still delivered if the window closes meanwhile
      })
        .catch(() => {}) // the next change or flush sends a newer position anyway
        .finally(() => inFlight.delete(request));
      inFlight.add(request);
    }
  }

  // Move to the place another device has saved since this viewer last looked, unless
  // the Book has been moved here meanwhile: then this window's place is the newer one.
  async function catchUp() {
    await restored.promise;
    const before = lastKnown;
    await savesSettled(); // this window's own newer save mustn't be overtaken
    const fromServer = await fetchPosition(positionUrl);
    const save = saveOf(fromServer);
    if (!save || save.writer === WRITER || sameSave(save, shownSave)) return;
    if (!stillShowing() || !measure(app.pdfViewer)) return; // hidden: it catches up when shown
    const number = clampPage(app.pdfViewer, fromServer.locator.value);
    await loadPage(app, number);
    // Moved here while the server was asked: this window's place is the newer one.
    if (!stillShowing() || unsent || lastKnown !== before) return;
    restore(app.pdfViewer, number, fromServer);
    shownSave = save;
    arrive(number, fromServer);
    if (holding) holding.turnedTo = null; // the other device's place, not ours, stands now
    holding?.onMoved(number);
  }

  // Put the top of a page at the top of the viewer: at once if the page has been loaded.
  function scrollToPage(number) {
    scrollTarget = number;
    if (!isPlainVertical(app.pdfViewer)) {
      app.pdfViewer.currentPageNumber = number; // the viewer's own way, in every other layout
      return Promise.resolve();
    }
    const scroll = () => {
      if (!stillShowing() || scrollTarget !== number || app.pdfViewer.container.clientHeight === 0) return;
      const page = app.pdfViewer.getPageView(number - 1).div;
      app.pdfViewer.container.scrollTop += pageTop(app.pdfViewer, page);
    };
    if (app.pdfViewer.getPageView(number - 1).pdfPage) return Promise.resolve(scroll());
    return loadPage(app, number).then(scroll);
  }

  // Book Mode takes over (ADR 0009): until release(), it turns the pages and the viewer
  // follows. Null if the viewer has gone. `onMoved(page)` hears of a catch-up.
  async function hold(onMoved) {
    await restored.promise;
    if (!stillShowing()) return null;
    await whenShown(app.pdfViewer.container);
    const here = measure(app.pdfViewer);
    if (!stillShowing() || !here) return null;
    if (!isParked(here)) lastKnown = here;
    const taken = { onMoved, turnedTo: null };
    holding = taken;
    return {
      page: lastKnown.locator.value,
      document: app.pdfDocument,
      viewerDocument: viewerWindow.document,
      rotation: app.pdfViewer.pagesRotation,
      turnTo(number) {
        if (holding !== taken || !stillShowing()) return;
        taken.turnedTo = number;
        scrollToPage(number);
        moveTo({ ...lastKnown, locator: { type: "page", value: number }, scroll_ratio: 0 });
      },
      release() {
        if (holding !== taken) return;
        holding = null;
        if (taken.turnedTo === null || !stillShowing()) return;
        scrollToPage(taken.turnedTo); // again: the window may have been resized or rotated since
        parked = measure(app.pdfViewer);
      },
    };
  }

  return {
    hold,
    // The page being read, once the saved place is restored; null if the viewer has gone.
    async currentPage() {
      await restored.promise;
      if (!stillShowing()) return null;
      const here = measure(app.pdfViewer);
      const ours = holding || isParked(here);
      return (ours ? lastKnown : here ?? lastKnown)?.locator.value ?? null;
    },
    // Show the top of the page at the current zoom, once the saved place is restored,
    // so the restore can't land after it (or a page-1 view be saved meanwhile).
    async goToPage(number) {
      await restored.promise;
      if (!stillShowing()) return;
      await scrollToPage(clampPage(app.pdfViewer, number));
    },
    // Coming back to the Book: catch up with another device. One at a time.
    catchUp() {
      catchingUp ??= catchUp().finally(() => (catchingUp = null));
      return catchingUp;
    },
    // The window is going away: send the latest position now, by beacon.
    flush() {
      send({ closing: true });
    },
    // Send the latest position now, without waiting out the 2 s between saves.
    save() {
      send();
    },
    // The Book is closed or its viewer discarded: save its last position.
    stop() {
      send();
      stopped = true;
      app.eventBus?.off("updateviewarea", onViewChanged);
    },
  };
}

// Which page load saved a position, and its how-manyth save; null for none.
function saveOf(position) {
  return position ? { writer: position.writer, sequence: position.sequence } : null;
}

function sameSave(a, b) {
  return b !== null && a.writer === b.writer && a.sequence === b.sequence;
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

async function fetchPosition(url) {
  try {
    const response = await fetch(url);
    return response.ok ? (await response.json()).position : null;
  } catch {
    return null; // nothing to restore; the Book opens at its start
  }
}

function clampPage(pdfViewer, number) {
  return Math.min(Math.max(number, 1), pdfViewer.pagesCount);
}

// Until a page is fetched the viewer sizes it like page 1, and scans often mix sizes:
// fetch the page to restore to first, as the viewer itself would, so the offset is exact.
async function loadPage(app, number) {
  const pageView = app.pdfViewer.getPageView(number - 1);
  if (pageView.pdfPage) return;
  try {
    const pdfPage = await app.pdfDocument.getPage(number);
    if (!pageView.pdfPage) pageView.setPdfPage(pdfPage);
  } catch {
    // restore with the estimated size; the page is still roughly right
  }
}

function restore(pdfViewer, number, position) {
  const { zoom, scroll_ratio: ratio } = position;
  pdfViewer.currentScaleValue = typeof zoom === "number" ? String(zoom / 100) : zoom;
  const page = pdfViewer.getPageView(number - 1).div;
  pdfViewer.container.scrollTop += pageTop(pdfViewer, page) + ratio * page.clientHeight;
}

// A viewer in a background Reader Tab is hidden, and nothing in it has a size: a place
// can be neither restored nor measured until it is shown.
function whenShown(container) {
  if (container.clientHeight > 0) return Promise.resolve();
  return new Promise((resolve) => {
    const observer = new container.ownerDocument.defaultView.ResizeObserver(() => {
      if (container.clientHeight === 0) return;
      observer.disconnect();
      resolve();
    });
    observer.observe(container);
  });
}

// The page being read, and how far down it the top of the viewer is; null while hidden.
function measure(pdfViewer) {
  if (!pdfViewer.pagesCount || pdfViewer.container.clientHeight === 0) return null;
  const number = isPlainVertical(pdfViewer) ? topPage(pdfViewer) : pdfViewer.currentPageNumber;
  const page = pdfViewer.getPageView(number - 1).div;
  const height = page.isConnected ? page.clientHeight : 0;
  const ratio = height > 0 ? -pageTop(pdfViewer, page) / height : 0;
  return {
    format: "pdf",
    locator: { type: "page", value: number },
    zoom: zoomOf(pdfViewer.currentScaleValue),
    scroll_ratio: Math.round(Math.min(Math.max(ratio, 0), 1) * 10000) / 10000,
  };
}

// Pages stacked one under another, every page in the DOM: the default, and the only
// layout where the page at the top edge can be found by position. Page scrolling,
// presentation mode, spreads and horizontal scrolling fall back to the viewer's page.
function isPlainVertical(pdfViewer) {
  return (
    pdfViewer.scrollMode === SCROLL_VERTICAL &&
    pdfViewer.spreadMode === SPREAD_NONE &&
    !pdfViewer.isInPresentationMode
  );
}

// The last page whose top is at or above the viewer's top edge.
function topPage(pdfViewer) {
  let low = 0;
  let high = pdfViewer.pagesCount - 1;
  while (low < high) {
    const middle = Math.ceil((low + high) / 2);
    if (pageTop(pdfViewer, pdfViewer.getPageView(middle).div) <= 0) low = middle;
    else high = middle - 1;
  }
  return low + 1;
}

// Where a page's content starts, in pixels below the viewer's top edge (negative: above).
function pageTop(pdfViewer, page) {
  const top = page.getBoundingClientRect().top - pdfViewer.container.getBoundingClientRect().top;
  return top + page.clientTop;
}

// A named mode stays named, so fit-width still fits after the window is resized.
function zoomOf(scaleValue) {
  if (ZOOM_MODES.includes(scaleValue)) return scaleValue;
  return Math.round(parseFloat(scaleValue) * 100 * 100) / 100;
}

function samePosition(a, b) {
  return (
    b !== null &&
    a.locator.value === b.locator.value &&
    a.zoom === b.zoom &&
    Math.abs(a.scroll_ratio - b.scroll_ratio) < REFIT_SLACK
  );
}
