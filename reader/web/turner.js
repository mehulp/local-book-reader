// Turns Book Mode's pages: runs the curl for a key or a click, lets a page be taken hold
// of and dragged, and says when it has landed. One leaf is in the air at a time.
//
// The host gives it `scene(by)`: the pictures a turn of `by` needs ({ front, back, left,
// right }, the leaf's two sides and the pages left lying), or null if they aren't drawn yet.
// It is told `landed(by)` when the turn completes, and `landing(ms)` as a turn that will
// complete sets off on the rest of its way.

import { createLeaf } from "./page-turn.js";

const DURATION_MS = 500;
const SHORTEST_MS = 140; // the rest of a turn let go of near its end
const LIFT = 0.14; // how far the corner rises on its way over, in page heights

export function createTurner({ curl, scene, landed, landing }) {
  let size = null; // { w, h, two }
  let turn = null; // the leaf in the air
  let frame = null;

  const canTurn = () => size && curl?.usable() && !matchMedia("(prefers-reduced-motion: reduce)").matches;

  // Lift a leaf: forward and, with two pages, backward, it starts where it lies; with one
  // page, a turn back is the previous leaf's turn run in reverse.
  function lift(by, cornerY) {
    const pictures = canTurn() && scene(by);
    if (!pictures) return null;
    const leaf = createLeaf(size.w, size.h, cornerY);
    const reverse = !size.two && by < 0;
    turn = {
      by,
      leaf,
      pictures,
      reverse,
      side: size.two ? by : 1, // -1: the same shape mirrored about the spine
      at: reverse ? leaf.turned : leaf.home,
      goal: null, // where it is animating to
    };
    draw();
    return turn;
  }

  const completes = (t, goal) => goal === (t.reverse ? t.leaf.home : t.leaf.turned);
  const goalFor = (t, complete) => (complete !== t.reverse ? t.leaf.turned : t.leaf.home);

  function draw() {
    curl.draw(turn.pictures, turn.leaf.foldAt(turn.at), turn.side);
  }

  // Once a frame, however often the pointer moves.
  function drawSoon() {
    frame ??= requestAnimationFrame(() => {
      frame = null;
      if (turn) draw();
    });
  }

  // Run the corner from where it is to `goal`, lifting it on the way.
  function animate(goal, duration, rise) {
    const t = turn;
    t.goal = goal;
    cancelAnimationFrame(frame); // a drag's last draw, still waiting
    if (completes(t, goal)) landing(duration);
    const from = t.at;
    const started = performance.now();
    const step = (now) => {
      const k = Math.min(Math.max((now - started) / duration, 0), 1);
      if (k >= 1) return end();
      const eased = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
      const up = rise * Math.sin(Math.PI * eased) * (t.leaf.home.y ? -1 : 1);
      t.at = t.leaf.constrain({ x: from.x + (goal.x - from.x) * eased, y: from.y + (goal.y - from.y) * eased + up });
      draw();
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
  }

  // The leaf comes to rest: told of if it turned, and the curl's layer cleared away once
  // the host has drawn the pages underneath.
  // Take the leaf out of the air; returns it, or null if there was none.
  function drop() {
    const t = turn;
    cancelAnimationFrame(frame);
    frame = null;
    turn = null;
    return t;
  }

  function end() {
    const t = drop();
    if (!t) return;
    if (t.goal && completes(t, t.goal)) landed(t.by);
    else curl.hide();
  }

  return {
    inAir: () => turn !== null,
    resize(next) {
      size = next;
    },
    // Turn by one with the curl; false if it can't, and the host should just change pages.
    turn(by, cornerY) {
      const t = lift(by, cornerY ?? size?.h);
      if (!t) return false;
      animate(goalFor(t, true), DURATION_MS, size.h * LIFT);
      return true;
    },
    // Take hold of the page a turn of `by` would lift. Null if there's no curl for it.
    grab(by, cornerY) {
      const t = lift(by, cornerY);
      if (!t) return null;
      const from = t.at;
      return {
        // The pointer has moved (dx, dy) since it took hold.
        move(dx, dy) {
          if (turn !== t || t.goal) return;
          const gain = size.two ? 1.4 : 2.2; // the corner travels further than the finger must
          t.at = t.leaf.constrain({ x: Math.min(from.x + dx * t.side * gain, size.w), y: from.y + dy });
          drawSoon();
        },
        // Let go: with a flick it goes the way it was flicked, else past half way it goes over.
        release(flick) {
          if (turn !== t || t.goal) return;
          const past = t.leaf.progressAt(t.at) > 0.5;
          const over = flick ? flick * t.side < 0 : past; // over: towards the turned side
          const complete = over !== t.reverse;
          const goal = goalFor(t, complete);
          const share = Math.abs(goal.x - t.at.x) / (2 * size.w);
          animate(goal, Math.max(DURATION_MS * share, SHORTEST_MS), 0);
        },
        // The gesture was taken away (by the system): the page falls back.
        cancel() {
          if (turn !== t || t.goal) return;
          animate(goalFor(t, false), SHORTEST_MS, 0);
        },
      };
    },
    // Land the leaf in the air now: a held one falls back, one on its way arrives.
    finish: end,
    // Forget the leaf in the air, turned or not.
    abandon() {
      drop();
      curl?.hide();
    },
  };
}
