// Book Mode (ADR 0009): a layer over the active Reader Tab's viewer that shows one Spread
// at a time and turns through them by click and key. It draws from the viewer's own open
// document, and its pages are pictures. The viewer stays the source of the Reading
// Position: it is held while Book Mode is up, and told each page turned to.

import { createPageBitmaps } from "./page-bitmaps.js";
import { createSpreads } from "./spread.js";

const MARGIN = 24; // CSS px around the pages
const MAX_PIXEL_RATIO = 2;
// Two pages once the window has most of the room for two at full height.
const TWO_PAGES_FROM = 1.6; // times one page's width at full height
const CLICK_SLOP = 6; // px a pointer may move and still be a click
const NEXT_KEYS = { ArrowRight: 1, ArrowLeft: -1, PageDown: 1, PageUp: -1, " ": 1 };

// `onLeave()` is the reader asking for Document Mode.
export function createBookMode({ element, onLeave }) {
  const canvas = element.querySelector("canvas");
  let sessions = 0; // openings and closings so far; an earlier one still on its way is dropped
  let view = null; // while open: { turn, show, close }

  // Cover the viewer in `iframe`, held through its position `keeper`, if the tab still
  // `wanted()` Book Mode once it is.
  async function open(keeper, iframe, wanted) {
    close();
    const session = ++sessions;
    let show = null;
    const held = await keeper.hold((page) => show?.(page));
    if (!held) return;
    const aspect = await aspectOf(held);
    if (session !== sessions || !wanted()) return held.release();
    element.hidden = false;
    iframe.inert = true;
    element.focus({ preventScroll: true });
    view = createView(held, aspect, iframe);
    show = view.moved;
  }

  function close() {
    sessions += 1;
    view?.close();
    view = null;
  }

  function createView(held, aspect, iframe) {
    const listening = new AbortController();
    const until = { signal: listening.signal };
    const count = held.document.numPages;
    let page = held.page; // the page Book Mode is at: it picks the Spread
    let spreads = null;
    let size = null; // of one page, in CSS px
    let bitmaps = null;
    let paints = 0;

    function layOut() {
      const width = element.clientWidth - 2 * MARGIN;
      const height = element.clientHeight - 2 * MARGIN;
      if (width <= 0 || height <= 0) return;
      const two = width > height * aspect * TWO_PAGES_FROM;
      const w = Math.floor(Math.min(width / (two ? 2 : 1), height * aspect));
      const ratio = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO);
      spreads = createSpreads(count, two);
      size = { w, h: Math.floor(w / aspect), ratio };
      canvas.width = Math.round(element.clientWidth * ratio);
      canvas.height = Math.round(element.clientHeight * ratio);
      bitmaps?.close();
      bitmaps = createPageBitmaps(held, Math.round(size.w * ratio), Math.round(size.h * ratio));
      paint();
    }

    async function paint() {
      const painting = ++paints;
      const index = spreads.indexOf(page);
      const sides = spreads.sides(index);
      const pictures = bitmaps;
      const drawn = await Promise.all(
        Object.entries(sides).map(async ([side, number]) => [side, number && (await pictures.get(number))]),
      );
      if (painting !== paints || listening.signal.aborted) return;
      const context = canvas.getContext("2d");
      context.clearRect(0, 0, canvas.width, canvas.height);
      const w = Math.round(size.w * size.ratio);
      const centre = Math.round(canvas.width / 2);
      const top = Math.round((canvas.height - size.h * size.ratio) / 2);
      const x = { left: centre - w, right: centre, only: centre - Math.round(w / 2) };
      for (const [side, picture] of drawn) if (picture) context.drawImage(picture, x[side], top);
      canvas.setAttribute("aria-label", nameOf(spreads.pagesOf(index)));
      prepare(index);
    }

    // Draw the neighbouring Spreads ahead of time, and forget those further off.
    function prepare(index) {
      const near = [index, index + 1, index - 1].flatMap((i) =>
        i >= spreads.first && i <= spreads.last ? spreads.pagesOf(i) : [],
      );
      bitmaps.keep(near);
      for (const number of near) bitmaps.get(number);
    }

    function nameOf(numbers) {
      const pages = numbers.length > 1 ? `Pages ${numbers.join("–")}` : `Page ${numbers[0]}`;
      return `${pages} of ${count}`;
    }

    // Show the Spread at `index`, and put the Reading Position at its lowest page.
    function goTo(index) {
      if (index < spreads.first || index > spreads.last || index === spreads.indexOf(page)) return;
      page = spreads.pagesOf(index)[0];
      held.turnTo(page);
      paint();
    }

    const turn = (by) => goTo(spreads.indexOf(page) + by);

    window.addEventListener(
      "keydown",
      (event) => {
        if (!spreads || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
        if (event.key === "Escape") {
          if (!document.querySelector("dialog[open], :popover-open")) onLeave();
          return;
        }
        // Typing, and pressing a button, stay what they are.
        if (event.target.closest?.("input, textarea, select, dialog, [popover]")) return;
        if (event.key === " " && event.target.closest?.("button")) return;
        if (event.key in NEXT_KEYS) turn(event.key === " " && event.shiftKey ? -1 : NEXT_KEYS[event.key]);
        else if (event.key === "Home") goTo(spreads.first);
        else if (event.key === "End") goTo(spreads.last);
        else return;
        event.preventDefault();
      },
      until,
    );

    let press = null;
    element.addEventListener("pointerdown", (event) => (press = event.button === 0 ? event : null), until);
    element.addEventListener(
      "pointerup",
      (event) => {
        const from = press;
        press = null;
        if (!spreads || from?.pointerId !== event.pointerId) return;
        if (Math.hypot(event.clientX - from.clientX, event.clientY - from.clientY) > CLICK_SLOP) return;
        const box = element.getBoundingClientRect();
        // The right of the open pages goes on; with one page, its right two thirds.
        const back = spreads.two ? box.width / 2 : box.width / 2 - size.w / 6;
        turn(event.clientX - box.left > back ? 1 : -1);
      },
      until,
    );

    const resized = new ResizeObserver(() => layOut());
    resized.observe(element); // lays out at once, and again on a resize or rotation

    return {
      // The viewer moved for another reason, such as a catch-up from another device.
      moved(number) {
        page = number;
        if (spreads) paint();
      },
      // Jump to the Spread holding a page, such as a Bookmark's.
      goToPage(number) {
        if (spreads) goTo(spreads.indexOf(number));
      },
      close() {
        listening.abort();
        resized.disconnect();
        bitmaps?.close();
        held.release();
        iframe.inert = false;
        element.hidden = true;
        canvas.width = canvas.height = 0;
        canvas.removeAttribute("aria-label");
      },
    };
  }

  // The shape of a page, width over height: the second's, as a cover can differ.
  async function aspectOf({ document: pdf, rotation }) {
    const page = await pdf.getPage(Math.min(2, pdf.numPages));
    const viewport = page.getViewport({ scale: 1, rotation: (page.rotate + rotation) % 360 });
    return viewport.width / viewport.height;
  }

  return { open, close, isOpen: () => view !== null, goToPage: (number) => view?.goToPage(number) };
}
