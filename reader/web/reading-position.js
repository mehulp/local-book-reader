// Keeps one open Book's Reading Position in step with its PDF.js viewer (ADR 0004, 0005).
//
// 1. Once the viewer has set up its first view, restore the saved page, zoom mode and
//    offset within the page.
// 2. Only then start watching, so the page-1 view the viewer shows while it loads can
//    never overwrite the saved place.
// 3. Save only what changed, at most once every 2 s, and flush at once when asked
//    (window hidden or closing, Book closed).

const SAVE_INTERVAL_MS = 2000;
const PAGES_LOADED_TIMEOUT_MS = 10000; // how long PDF.js itself waits before restoring
const ZOOM_MODES = ["page-width", "page-fit", "page-actual", "auto"];

export function keepReadingPosition(viewerWindow, positionUrl) {
  const saved = fetchPosition(positionUrl);
  const app = viewerWindow.PDFViewerApplication;
  let watching = false;
  let stopped = false;
  let lastKnown = null; // what was restored or last measured; a save goes out when this changes
  let unsent = null;
  let lastSentAt = -Infinity;
  let timer = null;

  app.initializedPromise.then(() => {
    app.eventBus.on("documentinit", restoreThenWatch, { once: true });
  });

  async function restoreThenWatch() {
    const position = await saved;
    await Promise.race([app.pdfViewer.pagesPromise, delay(PAGES_LOADED_TIMEOUT_MS)]);
    if (stopped) return;
    if (position) restore(app.pdfViewer, position);
    lastKnown = measure(app.pdfViewer);
    app.eventBus.on("updateviewarea", onViewChanged);
    watching = true;
  }

  function onViewChanged() {
    const current = measure(app.pdfViewer);
    if (!current || samePosition(current, lastKnown)) return;
    lastKnown = current;
    unsent = current;
    const wait = lastSentAt + SAVE_INTERVAL_MS - Date.now();
    if (wait <= 0) send();
    else timer ??= setTimeout(send, wait);
  }

  function send({ closing = false } = {}) {
    clearTimeout(timer);
    timer = null;
    if (!unsent) return;
    const body = JSON.stringify(unsent);
    unsent = null;
    lastSentAt = Date.now();
    if (closing) {
      navigator.sendBeacon(positionUrl, body); // sent as text/plain; the server reads JSON
    } else {
      fetch(positionUrl, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body,
        keepalive: true,
      }).catch(() => {}); // the next change or flush sends a newer position anyway
    }
  }

  return {
    // Send the latest position now, by a request that survives the page going away.
    flush() {
      if (watching) send({ closing: true });
    },
    stop() {
      this.flush();
      stopped = true;
      if (watching) app.eventBus.off("updateviewarea", onViewChanged);
    },
  };
}

async function fetchPosition(url) {
  try {
    const response = await fetch(url);
    return response.ok ? (await response.json()).position : null;
  } catch {
    return null; // nothing to restore; the Book opens at its start
  }
}

function restore(pdfViewer, position) {
  const { zoom, locator, scroll_ratio: ratio } = position;
  pdfViewer.currentScaleValue = typeof zoom === "number" ? String(zoom / 100) : zoom;
  const number = Math.min(Math.max(locator.value, 1), pdfViewer.pagesCount);
  const page = pdfViewer.getPageView(number - 1).div;
  pdfViewer.container.scrollTop += pageTop(pdfViewer, page) + ratio * page.clientHeight;
}

// The page at the top of the viewer, and how far down it the top edge is.
function measure(pdfViewer) {
  const count = pdfViewer.pagesCount;
  if (!count) return null;
  let low = 0;
  let high = count - 1;
  while (low < high) {
    // the last page whose top is at or above the viewer's top edge
    const middle = Math.ceil((low + high) / 2);
    if (pageTop(pdfViewer, pdfViewer.getPageView(middle).div) <= 0) low = middle;
    else high = middle - 1;
  }
  const page = pdfViewer.getPageView(low).div;
  const ratio = -pageTop(pdfViewer, page) / page.clientHeight;
  return {
    format: "pdf",
    locator: { type: "page", value: low + 1 },
    zoom: zoomOf(pdfViewer.currentScaleValue),
    scroll_ratio: Math.round(Math.min(Math.max(ratio, 0), 1) * 10000) / 10000,
  };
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
    a.scroll_ratio === b.scroll_ratio
  );
}

function delay(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}
