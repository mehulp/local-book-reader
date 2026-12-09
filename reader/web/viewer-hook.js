// Configures each embedded PDF.js viewer before it starts (ADR 0004).
//
// The stock viewer announces itself with a "webviewerloaded" event on the parent
// document, which is the supported moment to set its options.

const VIEW_HISTORY_KEY = "pdfjs.history";
const VIEW_ON_LOAD_INITIAL = 1; // PDF.js ViewOnLoad.INITIAL

// `onViewerLoaded(viewerWindow)` runs for each viewer once it is configured.
export function configureEmbeddedViewers(doc = document, onViewerLoaded = () => {}) {
  doc.addEventListener("webviewerloaded", (event) => {
    configureViewer(event.detail.source);
    onViewerLoaded(event.detail.source);
  });
}

function configureViewer(viewerWindow) {
  const options = viewerWindow.PDFViewerApplicationOptions;
  // Our options win over anything the viewer saved as preferences.
  options.set("disablePreferences", true);
  // Load large scans in ranges: only the parts needed for the pages on screen.
  options.set("disableRange", false);
  options.set("disableStream", true);
  options.set("disableAutoFetch", true);
  // The Reader State is the only source of truth for where a Book was left off.
  options.set("disableHistory", true);
  options.set("viewOnLoad", VIEW_ON_LOAD_INITIAL);
  blockViewHistory(viewerWindow);
}

// `disableHistory` only covers the viewer's back/forward handling. Its resume store
// (ViewHistory, saved under "pdfjs.history") is written regardless, so give the
// viewer a localStorage that drops that one key and passes everything else through.
function blockViewHistory(viewerWindow) {
  const storage = viewerWindow.localStorage;
  const filtered = {
    getItem: (key) => (key === VIEW_HISTORY_KEY ? null : storage.getItem(key)),
    setItem: (key, value) => {
      if (key !== VIEW_HISTORY_KEY) storage.setItem(key, value);
    },
    removeItem: (key) => storage.removeItem(key),
  };
  Object.defineProperty(viewerWindow, "localStorage", { value: filtered, configurable: true });
}
