// Book Mode (ADR 0009): a layer over the active Reader Tab's viewer that shows one Spread
// at a time and turns through them by click, drag and key, with a curl (turner.js). It draws from the viewer's own open
// document, and its pages are pictures. The viewer's position keeper still saves the
// Reading Position: Book Mode holds it, and tells it each page turned to. Its controls are
// in book-controls.js.

import { createBookControls } from "./book-controls.js";
import { createCurl } from "./curl.js";
import { createPageBitmaps, viewportOf } from "./page-bitmaps.js";
import { createPageSound } from "./page-sound.js";
import { createSpreads } from "./spread.js";
import { createTurner } from "./turner.js";

const MARGIN = 24; // CSS px around the pages
const MAX_PIXEL_RATIO = 2;
// Two pages once the window has most of the room for two at full height.
const TWO_PAGES_FROM = 1.6; // times one page's width at full height
const CLICK_SLOP = { mouse: 6, touch: 14, pen: 10 }; // px a pointer may move and still be a click
// Let go while still moving this fast, this soon after the last move, is a flick.
const FLICK_SPEED = 0.35; // px a ms
const FLICK_WITHIN_MS = 120;
const TURN_KEYS = { ArrowRight: 1, ArrowLeft: -1, PageDown: 1, PageUp: -1, " ": 1 };

// `onLeave()` is the reader asking for Document Mode.
export function createBookMode({ element, onLeave }) {
  const canvas = element.querySelector("canvas");
  const sound = createPageSound({ onReady: () => (element.dataset.sound = "ready") });
  const controls = createBookControls({ element, sound, onLayoutChange: () => view?.layOut({ anew: true }) });
  let sessions = 0; // openings and closings so far; an earlier one still on its way is dropped
  let view = null; // while open: { layOut, pagesShowing, moved, goToPage, close }
  let jump = null; // a page asked for while opening

  // Cover the viewer in `iframe`, held through its position `keeper`, if the tab is still
  // `stillAsked()` for Book Mode once it is.
  async function open(keeper, iframe, stillAsked) {
    const asked = jump; // while the tab's viewer was still loading
    close();
    jump = asked;
    const session = ++sessions;
    const held = await keeper.hold((page) => view?.moved(page));
    if (!held) return;
    let aspect = null;
    try {
      aspect = await aspectOf(held);
    } finally {
      // Never left holding: the viewer's own moves would go unsaved.
      if (aspect === null || session !== sessions || !stillAsked()) held.release();
    }
    if (session !== sessions || !stillAsked()) return;
    element.hidden = false;
    iframe.inert = true;
    controls.show();
    element.focus({ preventScroll: true });
    view = createView(held, aspect, iframe);
    if (jump !== null) view.goToPage(jump);
    jump = null;
  }

  function close() {
    sessions += 1;
    view?.close();
    view = null;
    jump = null;
  }

  function goToPage(number) {
    if (view) view.goToPage(number);
    else jump = number;
  }

  // The pages showing, left first; null until Book Mode has opened.
  const pagesShowing = () => view?.pagesShowing() ?? null;

  function createView(held, aspect, iframe) {
    const listening = new AbortController();
    const until = { signal: listening.signal };
    const count = held.document.numPages;
    let page = held.page; // the page Book Mode is at: it picks the Spread
    let spreads = null;
    let size = null; // of one page, in CSS px
    let bitmaps = null;
    let paints = 0;
    let heading = 1; // the way the last turn went: a quick next one is likely the same way
    const curl = createCurl(element);
    const turner = createTurner({
      curl,
      scene: sceneOf,
      landed(by) {
        goTo(spreads.indexOf(page) + by);
      },
      landing: sound.landing,
    });

    // `anew` when more than the room has changed.
    function layOut({ anew = false } = {}) {
      const width = element.clientWidth - 2 * MARGIN;
      const height = element.clientHeight - 2 * MARGIN;
      if (width <= 0 || height <= 0) return;
      if (!anew && size && element.clientWidth === size.boxWidth && element.clientHeight === size.boxHeight) return;
      const choice = controls.layout();
      const two = choice === "two" || (choice === "auto" && width > height * aspect * TWO_PAGES_FROM);
      turner.finish(); // a leaf in the air lands in the layout it was lifted in
      const w = Math.floor(Math.min(width / (two ? 2 : 1), height * aspect));
      const ratio = Math.min(window.devicePixelRatio || 1, MAX_PIXEL_RATIO);
      spreads = createSpreads(count, two);
      size = { w, h: Math.floor(w / aspect), ratio, boxWidth: element.clientWidth, boxHeight: element.clientHeight };
      canvas.width = Math.round(element.clientWidth * ratio);
      canvas.height = Math.round(element.clientHeight * ratio);
      bitmaps?.close();
      bitmaps = createPageBitmaps(held, Math.round(size.w * ratio), Math.round(size.h * ratio));
      turner.resize({ w: size.w, h: size.h, two });
      // Pages are placed on whole device pixels, or their text blurs.
      const snap = (css) => Math.round(css * ratio) / ratio;
      const origin = {
        x: snap(element.clientWidth / 2 - (two ? 0 : size.w / 2)),
        y: snap((element.clientHeight - size.h) / 2),
      };
      size.origin = origin;
      curl?.layout({ w: size.w, h: size.h, two, ratio, origin, viewport: { width: element.clientWidth, height: element.clientHeight } });
      paint();
    }

    async function paint() {
      const painting = ++paints;
      const index = spreads.indexOf(page);
      const sides = spreads.sides(index);
      const pictures = bitmaps;
      const near = nearPages(index);
      pictures.keep(near); // at once: pages skipped through aren't finished or kept
      delete element.dataset.ready;
      const drawn = await Promise.all(
        Object.entries(sides).map(async ([side, number]) => [side, number && (await pictures.get(number))]),
      );
      if (painting !== paints || listening.signal.aborted) return;
      drawResting(Object.fromEntries(drawn));
      canvas.setAttribute("aria-label", nameOf(spreads.pagesOf(index)));
      prepare(near);
    }

    // The Spread lying flat, with the shadow of the gutter between two pages.
    function drawResting(sides) {
      const context = canvas.getContext("2d");
      context.clearRect(0, 0, canvas.width, canvas.height);
      const w = Math.round(size.w * size.ratio);
      const h = Math.round(size.h * size.ratio);
      const spine = Math.round(size.origin.x * size.ratio);
      const top = Math.round(size.origin.y * size.ratio);
      const x = { left: spine - w, right: spine, only: spine };
      for (const [side, picture] of Object.entries(sides)) if (picture) context.drawImage(picture, x[side], top);
      if (spreads.two) shadeGutter(context, spine, top, w, h);
      hideCurl(); // the pages under a landed leaf are now drawn
    }

    // Unless another leaf is already in the air.
    function hideCurl() {
      if (!turner.inAir()) curl?.hide();
    }

    // As curl.js shades it, so nothing changes as a leaf lands.
    function shadeGutter(context, spine, top, w, h) {
      const reach = w * 0.14;
      const shade = context.createLinearGradient(spine - reach, 0, spine + reach, 0);
      for (const [at, dark] of [[0, 0], [0.25, 0.04], [0.375, 0.1], [0.5, 0.28], [0.625, 0.1], [0.75, 0.04], [1, 0]]) {
        shade.addColorStop(at, `rgb(0 0 0 / ${dark})`);
      }
      context.globalCompositeOperation = "source-atop"; // on the pages only
      context.fillStyle = shade;
      context.fillRect(spine - reach, top, 2 * reach, h);
      context.globalCompositeOperation = "source-over";
    }

    // What a turn by `by` needs, if it is all drawn: see turner.js.
    function sceneOf(by) {
      const index = spreads.indexOf(page);
      const target = index + by;
      if (target < spreads.first || target > spreads.last) return null;
      const here = spreads.sides(index);
      const there = spreads.sides(target);
      let numbers;
      if (spreads.two) {
        numbers =
          by > 0
            ? { front: here.right, back: there.left, left: here.left, right: there.right }
            : { front: here.left, back: there.right, left: there.left, right: here.right };
      } else {
        numbers = by > 0 ? { front: here.only, right: there.only } : { front: there.only, right: here.only };
      }
      const scene = {};
      for (const [part, number] of Object.entries(numbers)) {
        scene[part] = number && bitmaps.ready(number);
        if (number && !scene[part]) return null;
      }
      return scene;
    }

    // The pages of the Spread, its neighbours, and one further the way we're heading.
    function nearPages(index) {
      return [index, index + 1, index - 1, index + 2 * heading].flatMap((i) =>
        i >= spreads.first && i <= spreads.last ? spreads.pagesOf(i) : [],
      );
    }

    // Draw them ahead of time.
    function prepare(near) {
      const pictures = bitmaps;
      const painted = paints;
      Promise.all(near.map((number) => pictures.get(number))).then((drawn) => {
        if (painted !== paints || listening.signal.aborted) return;
        curl?.prepare(drawn.filter(Boolean));
        element.dataset.ready = "true"; // the next turn either way has its pictures
      });
    }

    function nameOf(numbers) {
      const pages = numbers.length > 1 ? `Pages ${numbers.join("–")}` : `Page ${numbers[0]}`;
      return `${pages} of ${count}`;
    }

    // Show the Spread at `index`, and put the Reading Position at its lowest page.
    function goTo(index) {
      if (index < spreads.first || index > spreads.last || index === spreads.indexOf(page)) return hideCurl();
      heading = Math.sign(index - spreads.indexOf(page));
      page = spreads.pagesOf(index)[0];
      held.turnTo(page);
      paint();
    }

    // Turn by one Spread: with the curl where it can, at once where not.
    function turn(by, { atOnce = false, cornerY } = {}) {
      sound.hush();
      turner.finish(); // a new turn doesn't wait for the one in the air
      if (atOnce || !turner.turn(by, cornerY)) goTo(spreads.indexOf(page) + by);
    }

    // Home, End and the like: no leaf turns.
    function jumpTo(index) {
      sound.hush();
      turner.finish();
      goTo(index);
    }

    window.addEventListener(
      "keydown",
      (event) => {
        if (!spreads || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
        // Typing, a dialog and a popover keep their keys, Escape included.
        if (event.target.closest?.("input, textarea, select, dialog, [popover]")) return;
        if (event.key === "Escape") {
          if (!document.querySelector("dialog[open], :popover-open")) onLeave();
          return;
        }
        if (event.key === " " && event.target.closest?.("button")) return;
        const by = event.key === " " && event.shiftKey ? -1 : TURN_KEYS[event.key];
        if (by) turn(by, { atOnce: event.repeat }); // a held key skips through
        else if (event.key === "Home") jumpTo(spreads.first);
        else if (event.key === "End") jumpTo(spreads.last);
        else return;
        event.preventDefault();
        element.focus({ preventScroll: true }); // off the top bar's buttons, which can then rest
      },
      until,
    );

    // A press that stays put is a click; one that moves takes hold of a page.
    let press = null; // { id, start, last, time, speed, way, grip }
    // Audio may only start from a gesture: these count as one, on iPad Safari too.
    for (const gesture of ["pointerup", "keydown", "click"]) {
      window.addEventListener(gesture, sound.unlock, { signal: listening.signal, capture: true });
    }
    const fromSpine = (event) => {
      const box = element.getBoundingClientRect();
      return { x: event.clientX - box.left - size.origin.x, y: event.clientY - box.top - size.origin.y };
    };
    const cornerFor = (point) => (point.y > size.h / 2 ? size.h : 0); // the nearer one

    element.addEventListener(
      "pointerdown",
      (event) => {
        if (!spreads || press || !event.isPrimary || event.button !== 0) return;
        if (controls.isNotForThePage(event)) return;
        element.setPointerCapture(event.pointerId);
        const point = fromSpine(event);
        press = { id: event.pointerId, start: point, last: point, time: event.timeStamp, speed: 0, way: 0, grip: null };
      },
      until,
    );
    element.addEventListener(
      "pointermove",
      (event) => {
        if (press?.id !== event.pointerId) return;
        const point = fromSpine(event);
        const dx = point.x - press.start.x;
        press.speed = (point.x - press.last.x) / Math.max(event.timeStamp - press.time, 1);
        press.last = point;
        press.time = event.timeStamp;
        if (!press.way) {
          if (Math.hypot(dx, point.y - press.start.y) <= CLICK_SLOP[event.pointerType]) return;
          press.way = dx < 0 ? 1 : -1; // the way it would turn
          sound.hush();
          turner.finish();
          press.grip = turner.grab(press.way, cornerFor(press.start));
        }
        press.grip?.move(dx, point.y - press.start.y);
      },
      until,
    );
    const letGo = (event) => {
      if (press?.id !== event.pointerId) return;
      const { start, last, time, speed, way, grip } = press;
      press = null;
      const taken = event.type === "pointercancel";
      if (!way) {
        if (taken || controls.bringsBackOnTap(event)) return;
        // The right of the open pages goes on; with one page, its right two thirds.
        const onFrom = spreads.two ? 0 : size.w / 3;
        turn(start.x > onFrom ? 1 : -1, { cornerY: cornerFor(start) });
        return;
      }
      const flicked = event.timeStamp - time < FLICK_WITHIN_MS && Math.abs(speed) > FLICK_SPEED;
      if (grip) {
        if (taken) grip.cancel();
        else grip.release(flicked ? Math.sign(speed) : 0);
        return;
      }
      // Without the curl, the same drag changes the page at once.
      const dx = (last.x - start.x) * -way;
      if (!taken && (flicked ? Math.sign(speed) === -way : dx > size.w / 3)) turn(way, { atOnce: true });
    };
    element.addEventListener("pointerup", letGo, until);
    element.addEventListener("pointercancel", letGo, until);

    layOut();
    const resized = new ResizeObserver(() => layOut());
    resized.observe(element); // again on a resize or rotation

    return {
      layOut,
      pagesShowing() {
        if (!spreads) return null;
        turner.finish(); // a page on its way over has been turned
        return spreads.pagesOf(spreads.indexOf(page));
      },
      // The viewer moved for another reason, such as a catch-up from another device.
      moved(number) {
        turner.abandon(); // the other device's place stands
        sound.hush();
        page = number;
        if (spreads) paint();
      },
      // Jump to the Spread holding a page, such as a Bookmark's.
      goToPage(number) {
        if (spreads) jumpTo(spreads.indexOf(number));
      },
      close() {
        turner.finish(); // a page on its way over has been turned
        sound.hush();
        listening.abort();
        resized.disconnect();
        curl?.close();
        bitmaps?.close();
        held.release();
        controls.hide();
        iframe.inert = false;
        element.hidden = true;
        delete element.dataset.ready;
        canvas.width = canvas.height = 0;
        canvas.removeAttribute("aria-label");
      },
    };
  }

  // The shape of a page, width over height: the second's, as a cover can differ.
  async function aspectOf({ document: pdf, rotation }) {
    const viewport = viewportOf(await pdf.getPage(Math.min(2, pdf.numPages)), rotation);
    return viewport.width / viewport.height;
  }

  return { open, close, goToPage, pagesShowing, unlockSound: sound.unlock, leaveFullScreen: controls.leaveFullScreen };
}
