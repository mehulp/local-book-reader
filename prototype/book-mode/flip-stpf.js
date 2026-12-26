// PROTOTYPE, throwaway. Variant B: StPageFlip 2.0.7, unmodified, in HTML mode. Every page is
// an empty element, and only those near the one being read are given a picture (<img>,
// because its one-page mode clones the element, and a cloned canvas is blank).

export async function createStPageFlip({ stage, layout, pages, page, sound, options, stats, bitmap, prune, onPage }) {
  const { w, h, spread } = layout;
  const host = document.createElement("div");
  host.className = "stf-host";
  const width = spread ? w * 2 : w;
  Object.assign(host.style, {
    width: `${width}px`,
    height: `${h}px`,
    left: `${(stage.clientWidth - width) / 2}px`,
    top: `${(stage.clientHeight - h) / 2}px`,
  });
  const book = document.createElement("div");
  host.append(book);
  stage.append(host);

  // In two-page layout a blank leads, so page 1 sits alone on the right.
  const lead = spread ? 1 : 0;
  const items = Array.from({ length: pages + lead }, (_, index) => {
    const item = document.createElement("div");
    item.className = "stf-page";
    const image = document.createElement("img");
    image.alt = "";
    if (index >= lead) item.append(image);
    return item;
  });
  const urls = new Map();
  let destroyed = false;

  async function fill(number) {
    const canvas = await bitmap(number);
    if (!canvas || destroyed || urls.has(number)) return;
    urls.set(number, null);
    const url = URL.createObjectURL(await new Promise((done) => canvas.toBlob(done, "image/jpeg", 0.92)));
    urls.set(number, url);
    items[number - 1 + lead].querySelector("img").src = url;
  }

  async function around(number) {
    const first = number - 4;
    const last = number + 5;
    prune(first, last);
    for (const [other, url] of urls) {
      if (url && (other < first || other > last)) {
        URL.revokeObjectURL(url);
        items[other - 1 + lead].querySelector("img").removeAttribute("src");
        urls.delete(other);
      }
    }
    for (let n = first; n <= last; n += 1) await fill(n);
  }

  await around(page);
  const flip = new window.St.PageFlip(book, {
    width: w,
    height: h,
    size: "fixed",
    usePortrait: !spread,
    flippingTime: options.duration,
    maxShadowOpacity: 0.5,
    mobileScrollSupport: false,
    startPage: page - 1 + lead,
  });
  flip.loadFromHTML(items);

  let state = "read";
  let turned = false;
  flip.on("changeState", ({ data }) => {
    if (data === "user_fold") sound.lift();
    if (data === "flipping") {
      if (state === "read") sound.lift();
      sound.swish(options.duration);
    }
    if (data === "read") {
      sound.drag(0);
      if (turned) sound.land();
      turned = false;
    }
    state = data;
  });
  flip.on("flip", ({ data }) => {
    turned = true;
    const number = Math.min(Math.max(data + 1 - lead, 1), pages);
    onPage(number);
    around(number);
  });

  let previous = null;
  const listening = new AbortController();
  addEventListener("pointermove", (event) => {
    if (state === "user_fold" && previous) {
      const distance = Math.hypot(event.clientX - previous.clientX, event.clientY - previous.clientY);
      sound.drag(distance / Math.max(event.timeStamp - previous.timeStamp, 1));
    }
    previous = event;
  }, { signal: listening.signal });

  async function jump(number) {
    const target = Math.min(Math.max(number, 1), pages);
    await around(target);
    flip.turnToPage(target - 1 + lead);
    onPage(target);
  }

  stats.worstFrame = 0; // it gives no way to time its frames

  return {
    turn(dir, { instant = false } = {}) {
      if (instant) return jump(flip.getCurrentPageIndex() + 1 - lead + dir * (spread ? 2 : 1));
      if (dir > 0) flip.flipNext();
      else flip.flipPrev();
    },
    jump,
    destroy() {
      destroyed = true;
      listening.abort();
      flip.destroy();
      host.remove();
      for (const url of urls.values()) if (url) URL.revokeObjectURL(url);
    },
  };
}
