// The passage last selected in a viewer's text layer, for "Bookmark this page" to quote
// (#52). It's forgotten when something in the viewer ends the selection: a click or tap
// there, a key pressed there, or a selection of anything else. It's kept when the selection
// goes for some other reason, such as focus leaving the viewer for our page, as a tap on the
// button does on the iPad, and through a pan or a pinch, which leave the selection be. It
// listens in the viewer's own document and adds nothing to it (ADR 0004).

import { pageNumberOf, textLayerRange } from "./text-layer.js";

// Keeps watching until `stop()`. `passage()` is { text, page } (the page it starts on), or
// null for none.
export function keepSelectedPassage(viewerWindow) {
  const doc = viewerWindow.document;
  const listening = new AbortController();
  const until = { signal: listening.signal };
  let passage = null;
  let actedOn = false; // pressed or typed in since it was kept: a collapse now is the viewer's

  doc.addEventListener("pointerdown", () => (actedOn = true), until);
  doc.addEventListener("pointercancel", () => (actedOn = false), until); // a pan or a pinch
  doc.addEventListener("keydown", () => (actedOn = true), until);
  doc.addEventListener(
    "selectionchange",
    () => {
      const selection = doc.getSelection();
      if (!selection || selection.isCollapsed) {
        if (actedOn && doc.hasFocus()) passage = null;
        return;
      }
      const range = textLayerRange(doc);
      const page = range && pageNumberOf(range.startContainer);
      passage = page ? { text: selection.toString(), page } : null;
      actedOn = false;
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
