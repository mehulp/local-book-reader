// The Library's scans as the Shelf shows them: a line of progress while one runs, and a
// Rescan button. Whenever a scan may have changed what the Shelf shows, onShelfChanged
// is called so the Shelf can load again. When a scan the reader asked for (a Rescan)
// finishes, onRescanned(titles) is called with the Titles of the Books it added (#65).

const POLL_MS = 500;

export function watchScans({ button, indicator, onShelfChanged, onRescanned = () => {} }) {
  let shelfVersion = null; // as of the last status seen
  let missedBaseline = false; // the first status couldn't be had: the Shelf may be behind
  let running = null; // null until a status says
  let pollPending = false;
  let sent = 0; // status requests so far
  let shown = 0; // the latest one shown: an older answer arriving late is ignored
  let handledScan = null; // the latest finished scan heard of; null until a status says
  let asked = false; // a Rescan was asked for, and its result isn't shown yet

  button.addEventListener("click", () => {
    button.disabled = true;
    asked = true;
    update("/api/rescan", { method: "POST" });
  });

  // Ask how scanning is going. The first answer sets the baseline: load the Shelf only
  // after it, and any later change to the Shelf is seen.
  function check() {
    return update("/api/scan-status");
  }

  async function update(url, options) {
    const request = ++sent;
    let status = null;
    try {
      const response = await fetch(url, options);
      if (response.ok) status = await response.json();
    } catch {
      // status stays null: see unanswered
    }
    if (request < shown) return;
    shown = request;
    // Nothing started and nothing runs (the Library's files are being moved, say): there
    // is no result to wait for.
    if (options && status && !status.started && !status.running) asked = false;
    if (status) show(status);
    else unanswered();
  }

  function show(status) {
    running = status.running;
    indicator.textContent = running ? describe(status) : "";
    button.disabled = running;
    const changed = shelfVersion === null ? missedBaseline : status.shelf_version !== shelfVersion;
    shelfVersion = status.shelf_version;
    if (changed) onShelfChanged();
    const last = status.last_scan;
    if (handledScan === null) handledScan = last.id; // what was there before is not news
    else if (last.id > handledScan) {
      handledScan = last.id;
      if (asked) {
        asked = false;
        onRescanned(last.added);
      }
    }
    if (running) pollSoon();
  }

  // No answer is no news: a scan that was running (or may be) still is, so keep asking.
  // One known to be idle stays so, with Rescan there to try again.
  function unanswered() {
    if (shelfVersion === null) missedBaseline = true;
    if (running === false) button.disabled = false;
    else pollSoon();
  }

  function pollSoon() {
    if (pollPending) return;
    pollPending = true;
    setTimeout(() => {
      pollPending = false;
      check();
    }, POLL_MS);
  }

  return {
    check,
    // Known to have no scan running, so the Shelf shows all the Library has to show.
    get idle() {
      return running === false;
    },
  };
}

function describe({ stage, done, total }) {
  const count = (n) => n.toLocaleString();
  switch (stage) {
    case "finding":
      return `Looking for Books… ${count(done)} found`;
    case "checking":
      return `Checking files… ${count(done)} of ${count(total)}`;
    case "reading":
      return `Reading Covers… ${count(done)} of ${count(total)}`;
    default:
      return "Scanning the Library…";
  }
}
