// The passage last selected in a viewer's text layer, for "Bookmark this page" to quote
// (#52). It's kept when the selection goes because focus left the viewer, as a tap on the
// button does on the iPad, and forgotten when something in the viewer ends it: a click or a
// tap on the pages, or a selection of anything else. It listens in the viewer's own
// document and adds nothing to it (ADR 0004).

import { pageNumberOf, textLayerRange } from "./text-layer.js";

// Keeps watching until `stop()`. `passage()` is { text, page } (the page it starts on), or
// null for none.
export function keepSelectedPassage(viewerWindow) {
  const doc = viewerWindow.document;
  const listening = new AbortController();
  const until = { signal: listening.signal };
  let passage = null;

  doc.addEventListener(
    "pointerdown",
    (event) => {
      if (event.target.closest?.("#viewer")) passage = null; // the pages, not a toolbar or scroll bar
    },
    until,
  );
  doc.addEventListener(
    "selectionchange",
    () => {
      const selection = doc.getSelection();
      if (!selection || selection.isCollapsed) return; // maybe only focus leaving the viewer
      const range = textLayerRange(doc);
      const page = range && pageNumberOf(range.startContainer);
      passage = page ? { text: selection.toString(), page } : null;
    },
    until,
  );

  return {
    passage: () => passage,
    forget() {
      passage = null;
    },
    stop() {
      listening.abort();
    },
  };
}
