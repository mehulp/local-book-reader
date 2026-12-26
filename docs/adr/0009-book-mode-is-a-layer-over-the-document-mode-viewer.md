# Book Mode is a layer over the Document Mode viewer, with our own page curl

**Status (2026-12-26):** accepted. It amends ADR 0004, which said there is no second viewer: there is still one PDF.js viewer per Reader Tab, but Book Mode is a second way of drawing its Book.

I want to read a Book as I would a physical one: pages that curl as they turn, the sound of paper, two pages side by side. The stock PDF.js viewer has spreads but no page turn, and the rest of the reader (Reading Positions, Bookmarks, other devices catching up) is built on that viewer.

## Decision

- **A layer, not a second reader.** Book Mode covers the window, the Reader Tab's viewer included; the top bar lies over it and rests with its controls. The viewer stays loaded and keeps its size underneath. Document Mode is that viewer, unchanged.
- **One copy of the PDF.** Book Mode draws its pages from the document the viewer already has open, so nothing is fetched or parsed twice.
- **The viewer stays the source of the Reading Position.** After a turn, Book Mode tells the viewer's existing position keeper the lowest-numbered page showing: the keeper scrolls the viewer there and saves that page (ADR 0005). It saves the page turned to, not what the viewer then measures, because near the end of a Book a small zoom can't scroll to it. No new position data, API or database column. When the viewer moves for another reason (a Bookmark, a catch-up from another device), Book Mode follows it.
- **Our own curl, in WebGL:** a grid bent round a cylinder, with shadows. No new dependency.
- **One recorded sound,** shipped with the app: "Pages that turn #8" by Joseph SARDIN, [BigSoundBank](https://bigsoundbank.com/pages-that-turn-8-s2215.html), CC0. The reader stays offline.
- **Pages are pictures.** There is no text selection, word lookup or quoting in Book Mode. The Dictionary is offered as its typed box only.

## Considered Options

- **StPageFlip:** tried beside our curl in a prototype. Its last release was 2.0.7 in April 2021; its image mode loads every page up front; it ignores screen density; and `destroy()` leaves its animation loop running. It also completes a one-page turn only after a much longer drag.
- **Animating inside the stock viewer:** this changes PDF.js, which ADR 0004 rules out.
- **A text layer in Book Mode,** for selection and lookup: a double-click or long press would compete with click and drag to turn. Document Mode already does both.
- **A synthesised sound, or one taken from another reader:** the first didn't sound like paper, and the second isn't ours to ship.

## Consequences

- One more hook to check on a PDF.js upgrade: drawing from the viewer's document, and following its page changes.
- PDF.js installs a PDF's embedded fonts in the viewer's own document, so pages may have to be drawn on a canvas made there and then copied out. The prototype didn't test this; it is checked first.
- Links, find, outline, thumbnails and zoom stay in Document Mode.
- A turn made in Book Mode leaves Document Mode at the top of that page, at the zoom it had. Entering and leaving without a turn moves nothing.
