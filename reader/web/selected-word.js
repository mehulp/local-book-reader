// A single word chosen in a viewer's text layer (#51): double-clicked with a mouse, or, by
// touch, selected and left alone for a moment (a long press on the iPad). It listens in the
// viewer's own document and adds nothing to it (ADR 0004). A selection of more than one
// word is someone choosing a passage to quote, and is left alone.

const SETTLED_MS = 400; // a touch selection unchanged this long is the one meant
const LONGEST_WORD = 64; // characters, as the Dictionary allows
const ONE_WORD = /^\p{L}+(?:['’-]\p{L}+)*$/u; // letters, with ' or - inside: o'clock, well-known
const AROUND = /^[\s\p{P}]+|[\s\p{P}]+$/gu; // spaces and punctuation around it

// The word, trimmed of what's around it; null for anything but one word.
function singleWord(text) {
  const word = text.replace(AROUND, "");
  return word.length <= LONGEST_WORD && ONE_WORD.test(word) ? word : null;
}

// `onWord(word, rect)` gets the word and where it is in the viewer's window; `onPageChanged()` is
// called when the viewer's page changes.
export function watchSelectedWord(viewerWindow, { touch, onWord, onPageChanged }) {
  const doc = viewerWindow.document;
  let settling = null;

  if (touch) {
    doc.addEventListener("selectionchange", () => {
      clearTimeout(settling);
      settling = setTimeout(reportSelection, SETTLED_MS);
    });
  } else {
    doc.addEventListener("dblclick", (event) => {
      if (inTextLayer(event.target)) reportSelection();
    });
  }
  const app = viewerWindow.PDFViewerApplication;
  app.initializedPromise.then(() => app.eventBus.on("pagechanging", onPageChanged));

  function reportSelection() {
    const selection = doc.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) return;
    const range = selection.getRangeAt(0);
    if (!inTextLayer(range.startContainer) || !inTextLayer(range.endContainer)) return;
    const word = singleWord(selection.toString());
    if (word) onWord(word, wordRect(range));
  }
}

function inTextLayer(node) {
  const element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
  return Boolean(element?.closest(".textLayer"));
}

// The box around the selection's text, leaving out the empty boxes a selection can have
// where it crosses from one of the text layer's spans to the next.
function wordRect(range) {
  const boxes = [...range.getClientRects()].filter((box) => box.width > 0 && box.height > 0);
  if (!boxes.length) return range.getBoundingClientRect();
  const left = Math.min(...boxes.map((box) => box.left));
  const top = Math.min(...boxes.map((box) => box.top));
  const right = Math.max(...boxes.map((box) => box.right));
  const bottom = Math.max(...boxes.map((box) => box.bottom));
  return { left, top, right, bottom, width: right - left, height: bottom - top };
}
