// What the page shows when it can't do its job: the Library drive isn't there (or its
// reader data can't be opened), with Retry; or the server has stopped.

const panel = document.getElementById("library-missing");
const heading = document.getElementById("library-missing-heading");
const advice = document.getElementById("library-advice");
const retry = document.getElementById("library-retry");
const retryStatus = document.getElementById("library-retry-status");
const stopped = document.getElementById("server-stopped");
let shown = null; // while the panel shows: resolves once Retry finds the Library open

// Resolves once the Library is open, saying why it isn't until then.
export async function libraryAvailable() {
  const status = await fetchLibraryStatus();
  if (status && !status.available) await showLibraryMissing(status);
  // (no answer at all: carry on, and what fails next says so)
}

// Shows why the Library can't be used, until Retry finds it open; resolves then.
export function showLibraryMissing(status) {
  if (shown) return shown;
  describe(status);
  retryStatus.textContent = "";
  panel.hidden = false;
  document.body.classList.add("no-library");
  shown = new Promise((resolve) => {
    retry.addEventListener("click", async function tryAgain() {
      retry.disabled = true;
      retryStatus.textContent = "";
      const again = await fetchLibraryStatus();
      retry.disabled = false;
      const at = new Date().toLocaleTimeString();
      if (again?.available) {
        retry.removeEventListener("click", tryAgain);
        panel.hidden = true;
        document.body.classList.remove("no-library");
        shown = null;
        resolve();
      } else if (!again) {
        retryStatus.textContent = `Couldn't reach the reader (${at}).`;
      } else {
        describe(again);
        retryStatus.textContent = again.reason === "cant_open" ? `Still can't open it (${at}).` : `Still not found (${at}).`;
      }
    });
  });
  return shown;
}

function describe({ reason, library_root }) {
  const root = document.createElement("span");
  root.className = "library-root";
  root.textContent = library_root;
  if (reason === "cant_open") {
    heading.textContent = "Couldn't open the Library";
    advice.replaceChildren(
      "Your Library is at ",
      root,
      ", but the reader couldn't open its data there (in .reader_state). The drive may be read-only or full.",
    );
  } else {
    heading.textContent = "Library drive not found";
    advice.replaceChildren("The reader is looking for your Library at ", root, ". Plug its drive in, then press Retry.");
  }
}

async function fetchLibraryStatus() {
  try {
    const response = await fetch("/api/library");
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

// Keeps the server running while the page is open, and hears back from each heartbeat.
// onLibraryLost is called when the Library drive is found to have gone.
export function watchServer({ onLibraryLost }) {
  const heartbeat = new Worker("/static/heartbeat-worker.js");
  heartbeat.onmessage = ({ data }) => {
    stopped.hidden = data.reached;
    document.body.classList.toggle("server-stopped", !data.reached);
    if (data.reached && data.library_available === false) onLibraryLost();
  };
  // Back from being hidden (or frozen): check at once rather than within 15 s.
  document.addEventListener("visibilitychange", () => {
    if (document.visibilityState === "visible") heartbeat.postMessage("beat");
  });
}

// The Library has gone while in use: say so, and once Retry finds it, start afresh.
export async function reopenWhenBack() {
  const status = await fetchLibraryStatus();
  if (!status || status.available) return;
  await showLibraryMissing(status);
  location.reload();
}
