// A single word chosen in a viewer's text layer (#51): double-clicked with a mouse, or, by
// touch, selected and left alone for a moment (a long press on the iPad). It listens in the
// viewer's own document and adds nothing to it (ADR 0004). A selection of more than one
// word is someone choosing a passage to quote, and is left alone.

const SETTLED_MS = 400; // a touch selection unchanged this long is the one meant
const LONGEST_WORD = 64; // characters, as the Dictionary allows
const ONE_WORD = /^\p{L}+(?:['’-]\p{L}+)*$/u; // letters, with ' or - inside: o'clock, well-known
const SPACES_AND_PUNCTUATION_AROUND = /^[\s\p{P}]+|[\s\p{P}]+$/gu;

// Watches the viewer in `iframe` until `stop()`, which is returned. Its callbacks:
// - onWord(word, where): a word was chosen; where() is its box in our page now, which moves
//   when the window is resized;
// - onBackInViewer(): a touch, a click or Esc in the viewer;
// - onWordLeft(): the view scrolled (a page change too), or by touch the selection grew
//   past one word, into a passage to quote.
export function watchSelectedWord(viewerWindow, iframe, { touch, onWord, onBackInViewer, onWordLeft }) {
  const doc = viewerWindow.document;
  const listening = new AbortController();
  const until = { signal: listening.signal };
  let settling = null;

  if (touch) {
    doc.addEventListener(
      "selectionchange",
      () => {
        clearTimeout(settling);
        settling = setTimeout(selectionSettled, SETTLED_MS);
      },
      until,
    );
  } else {
    doc.addEventListener("dblclick", (event) => inTextLayer(event.target) && choose(selectedRange()), until);
  }
  doc.addEventListener("pointerdown", () => onBackInViewer(), until);
  doc.addEventListener("keydown", (event) => event.key === "Escape" && onBackInViewer(), until);
  const app = viewerWindow.PDFViewerApplication;
  app.initializedPromise.then(() => {
    if (!listening.signal.aborted) app.pdfViewer.container.addEventListener("scroll", () => onWordLeft(), until);
  });

  function selectionSettled() {
    const range = selectedRange();
    if (range && !choose(range)) onWordLeft();
  }

  // Looks the selection up if it's one word, in this viewer while it shows (not a tab in the
  // background, or behind the Shelf); says whether it was.
  function choose(range) {
    if (!range || iframe.getClientRects().length === 0) return false;
    const word = singleWord(range.toString());
    if (word) onWord(word, () => inOurPage(wordBox(range)));
    return Boolean(word);
  }

  function selectedRange() {
    const selection = doc.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) return null;
    const range = selection.getRangeAt(0);
    return inTextLayer(range.startContainer) && inTextLayer(range.endContainer) ? range : null;
  }

  function inOurPage(box) {
    const frame = iframe.getBoundingClientRect();
    const left = frame.left + iframe.clientLeft + box.left;
    const top = frame.top + iframe.clientTop + box.top;
    return { left, top, right: left + box.width, bottom: top + box.height };
  }

  return {
    stop() {
      listening.abort();
      clearTimeout(settling);
    },
  };
}

// The word, trimmed of what's around it; null for anything but one word.
function singleWord(text) {
  const word = text.replace(SPACES_AND_PUNCTUATION_AROUND, "");
  return word.length <= LONGEST_WORD && ONE_WORD.test(word) ? word : null;
}

function inTextLayer(node) {
  const element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
  return Boolean(element?.closest(".textLayer"));
}

// The box around the selection's text in the viewer, leaving out the empty boxes a
// selection can have where it crosses from one of the text layer's spans to the next.
function wordBox(range) {
  const boxes = [...range.getClientRects()].filter((box) => box.width > 0 && box.height > 0);
  if (!boxes.length) return range.getBoundingClientRect();
  const left = Math.min(...boxes.map((box) => box.left));
  const top = Math.min(...boxes.map((box) => box.top));
  const right = Math.max(...boxes.map((box) => box.right));
  const bottom = Math.max(...boxes.map((box) => box.bottom));
  return { left, top, width: right - left, height: bottom - top };
}
