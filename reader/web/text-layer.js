// The viewer's text layer, where PDF.js lays each page's text over its picture, and what the
// reader selects there: a word to look up (#51) or a passage to quote (#52). It's read from
// the viewer's own document, and nothing is added to it (ADR 0004).

// The viewer's selection, if it's text in the text layer from end to end; otherwise null.
export function textLayerRange(doc) {
  const selection = doc.getSelection();
  if (!selection || selection.isCollapsed || selection.rangeCount === 0) return null;
  const range = selection.getRangeAt(0);
  return inTextLayer(range.startContainer) && inTextLayer(range.endContainer) ? range : null;
}

export function inTextLayer(node) {
  return Boolean(elementOf(node)?.closest(".textLayer"));
}

// The number of the page `node` is on, or null if it's on none.
export function pageNumberOf(node) {
  const number = Number(elementOf(node)?.closest(".page[data-page-number]")?.dataset.pageNumber);
  return Number.isInteger(number) && number > 0 ? number : null;
}

function elementOf(node) {
  return node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
}
