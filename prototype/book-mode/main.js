// PROTOTYPE, throwaway: loading, page bitmaps, controls, and the switch between variants.
import * as pdfjs from "/pdfjs/build/pdf.mjs";
import { createCurl } from "./curl.js";
import { createStPageFlip } from "./flip-stpf.js";
import { createSound } from "./sound.js";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdfjs/build/pdf.worker.mjs";
const PDF_OPTIONS = {
  cMapUrl: "/pdfjs/web/cmaps/",
  standardFontDataUrl: "/pdfjs/web/standard_fonts/",
  wasmUrl: "/pdfjs/web/wasm/",
  iccUrl: "/pdfjs/web/iccs/",
  disableAutoFetch: true,
};
const VARIANTS = { curl: createCurl, stpageflip: createStPageFlip };

const $ = (id) => document.getElementById(id);
const stage = $("stage");
const sound = createSound();
const options = { duration: 500 };
const stats = { turns: 0, renderMs: 0, worstFrame: 0 };
const variant = new URLSearchParams(location.search).get("variant") in VARIANTS
  ? new URLSearchParams(location.search).get("variant")
  : "curl";

let pdf = null;
let view = null;
let page = 1; // the first page showing
let cache = new Map(); // page number -> Promise of its bitmap (a canvas)
let layout = null;

async function open(source) {
  view?.destroy();
  view = null;
  await pdf?.loadingTask.destroy();
  pdf = await pdfjs.getDocument({ ...PDF_OPTIONS, ...source }).promise;
  page = 1;
  await rebuild();
}

// Page size in CSS pixels, taken from page 1's shape; other shapes are fitted inside it.
async function measure() {
  const viewport = (await pdf.getPage(1)).getViewport({ scale: 1 });
  const aspect = viewport.width / viewport.height;
  const width = stage.clientWidth - 48;
  const height = stage.clientHeight - 2 * ($("tools").offsetHeight + 20); // clear of the controls
  const chosen = $("layout").value;
  const spread = chosen === "auto" ? width > height * aspect * 1.6 : chosen === "2";
  const w = Math.floor(Math.min(width / (spread ? 2 : 1), height * aspect));
  return { spread, w, h: Math.floor(w / aspect), dpr: Math.min(devicePixelRatio || 1, 2) };
}

async function rebuild() {
  if (!pdf) return;
  view?.destroy();
  view = null;
  cache = new Map();
  layout = await measure();
  view = await VARIANTS[variant]({
    stage, layout, pages: pdf.numPages, page, sound, options, stats, bitmap, prune,
    onPage(number) {
      page = number;
      stats.turns += 1;
      report();
    },
  });
  report();
}

// The bitmap of a page at the size it is shown; null outside the Book.
function bitmap(number) {
  if (number < 1 || number > pdf.numPages) return Promise.resolve(null);
  if (!cache.has(number)) cache.set(number, render(number, layout, pdf));
  return cache.get(number);
}

async function render(number, { w, h, dpr }, document_) {
  const started = performance.now();
  const source = await document_.getPage(number);
  const base = source.getViewport({ scale: 1 });
  const viewport = source.getViewport({ scale: Math.min(w / base.width, h / base.height) * dpr });
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(w * dpr);
  canvas.height = Math.round(h * dpr);
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  await source.render({
    canvas,
    viewport,
    transform: [1, 0, 0, 1, (canvas.width - viewport.width) / 2, (canvas.height - viewport.height) / 2],
    background: "#fdfaf3",
  }).promise;
  source.cleanup();
  stats.renderMs = Math.round(performance.now() - started);
  report();
  return canvas;
}

// Keep only the pages near the one being read.
function prune(first, last) {
  for (const number of cache.keys()) if (number < first || number > last) cache.delete(number);
}

function report() {
  if (!pdf || !layout) return;
  const mb = (cache.size * layout.w * layout.h * layout.dpr ** 2 * 4) / 1e6;
  $("hud").textContent = [
    `page ${page} / ${pdf.numPages} · ${layout.spread ? "two pages" : "one page"}`,
    `${layout.w}×${layout.h} css @${layout.dpr}x`,
    `${cache.size} bitmaps ≈ ${mb.toFixed(0)} MB`,
    `last page drawn in ${stats.renderMs} ms`,
    `turns ${stats.turns} · worst frame ${stats.worstFrame || "–"} ms`,
  ].join("\n");
}

// Audio can only start from a tap, click or key press.
for (const type of ["pointerdown", "touchend", "keydown"]) addEventListener(type, () => sound.unlock(), true);

addEventListener("keydown", (event) => {
  if (event.target.matches("input, select")) return;
  const keys = { ArrowRight: 1, PageDown: 1, " ": event.shiftKey ? -1 : 1, ArrowLeft: -1, PageUp: -1 };
  if (event.key in keys) view?.turn(keys[event.key], { instant: event.repeat });
  else if (event.key === "Home") view?.jump(1);
  else if (event.key === "End") view?.jump(pdf.numPages);
  else if (event.key.toLowerCase() === "h") document.body.classList.toggle("quiet");
  else return;
  event.preventDefault();
});

$("sample").addEventListener("change", (event) => {
  event.target.blur();
  open({ url: event.target.value });
});
$("open").addEventListener("click", () => $("file").click());
$("file").addEventListener("change", async (event) => {
  const [file] = event.target.files;
  if (file) await open({ data: new Uint8Array(await file.arrayBuffer()) });
});
$("layout").addEventListener("change", (event) => {
  event.target.blur();
  rebuild();
});
$("speed").addEventListener("input", (event) => {
  options.duration = Number(event.target.value);
  $("speed-label").textContent = `${options.duration} ms`;
});
$("speed").addEventListener("change", (event) => {
  event.target.blur();
  if (variant === "stpageflip") rebuild(); // its duration is fixed when made
});
$("sound").addEventListener("click", (event) => {
  sound.enabled = !sound.enabled;
  event.target.setAttribute("aria-pressed", String(sound.enabled));
  event.target.blur();
});
$("sound-source").addEventListener("change", (event) => {
  sound.source = event.target.value;
  event.target.blur();
});
$("full").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen?.();
});
for (const button of document.querySelectorAll("[data-variant]")) {
  button.setAttribute("aria-pressed", String(button.dataset.variant === variant));
  button.addEventListener("click", () => (location.search = `?variant=${button.dataset.variant}`));
}
let resizing = null;
addEventListener("resize", () => {
  clearTimeout(resizing);
  resizing = setTimeout(rebuild, 250);
});

sound.load().then((sets) => {
  for (const name of sets) $("sound-source").add(new Option(name, name));
  const first = sets.includes("cc0-soft") ? "cc0-soft" : sets[0];
  if (first) $("sound-source").value = sound.source = first;
});
await open({ url: $("sample").value });
