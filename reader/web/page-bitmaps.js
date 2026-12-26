// The pages of a Book as pictures, drawn from the document its viewer already has open
// (ADR 0009). Only those asked to be kept stay in memory.

// A page as it is shown, turned as the reader turned it in the viewer.
export function viewportOf(page, rotation, scale = 1) {
  return page.getViewport({ scale, rotation: (page.rotate + rotation) % 360 });
}

// The canvas is made in the viewer's document because PDF.js installs a PDF's own fonts
// there: a canvas of ours wouldn't find them.
export function createPageBitmaps({ document: pdf, viewerDocument, rotation }, width, height) {
  const cache = new Map(); // page number -> { picture: Promise of a canvas, task, proxy }
  let closed = false;

  function get(number) {
    let entry = cache.get(number);
    if (!entry) {
      entry = {};
      cache.set(number, entry);
      entry.picture = render(number, entry).then((canvas) => (entry.canvas = canvas)).catch((error) => {
        if (cache.get(number) === entry) cache.delete(number); // try again when next asked
        if (!closed && error?.name !== "RenderingCancelledException") console.warn(`Page ${number}`, error);
        return null;
      });
    }
    return entry.picture;
  }

  async function render(number, entry) {
    const page = await pdf.getPage(number);
    if (closed || cache.get(number) !== entry) return null;
    entry.proxy = page;
    const natural = viewportOf(page, rotation);
    const viewport = viewportOf(page, rotation, Math.min(width / natural.width, height / natural.height));
    const canvas = viewerDocument.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    entry.task = page.render({
      canvas,
      viewport,
      // A page of another shape than the rest sits in the middle.
      transform: [1, 0, 0, 1, (width - viewport.width) / 2, (height - viewport.height) / 2],
      background: "white",
    });
    await entry.task.promise;
    return canvas;
  }

  function drop(number) {
    const entry = cache.get(number);
    if (!entry) return;
    cache.delete(number);
    entry.task?.cancel();
    entry.proxy?.cleanup(); // does nothing while the viewer is drawing that page too
    // Given back now, not when collected: iPad Safari limits all canvases together.
    if (entry.canvas) entry.canvas.width = entry.canvas.height = 0;
  }

  return {
    get,
    // The picture, if it has been drawn; else null.
    ready: (number) => cache.get(number)?.canvas ?? null,
    keep(numbers) {
      for (const number of [...cache.keys()]) if (!numbers.includes(number)) drop(number);
    },
    close() {
      closed = true;
      for (const number of [...cache.keys()]) drop(number);
    },
  };
}
