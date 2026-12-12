// Settings: the Library Root, chosen by pasting a folder's path or with Browse… (the
// system's own folder picker, where there is one). It's saved for the next start: the
// reader goes on with the Library it started with until it's closed and reopened.
// Settings also say when the server runs in Background Mode (ADR 0007), which is why it
// keeps running with no window; there's no stop button here, as one used from another
// device would leave no way to start it again.

const OURS = { "X-Local-Book-Reader": "page" }; // the server changes settings only for its own page
const CHECK_PAUSE_MS = 250; // after typing stops

export function createSettings() {
  const dialog = document.getElementById("settings-dialog");
  const inUse = document.getElementById("library-root-in-use");
  const pending = document.getElementById("library-root-pending");
  const backgroundMode = document.getElementById("background-mode");
  const box = document.getElementById("library-root-path");
  const browse = document.getElementById("library-root-browse");
  const problem = document.getElementById("library-root-problem");
  const warning = document.getElementById("library-root-warning");
  const save = document.getElementById("library-root-save");
  let checks = 0; // so an answer to an older check is ignored
  let checkTimer;

  document.getElementById("settings-close").addEventListener("click", () => dialog.close());
  box.addEventListener("input", () => {
    clearTimeout(checkTimer);
    save.disabled = true;
    checkTimer = setTimeout(check, CHECK_PAUSE_MS);
  });
  browse.addEventListener("click", async () => {
    browse.disabled = true;
    const answer = await send("/api/settings/browse"); // waits while the picker is open
    browse.disabled = false;
    if (!answer.ok) problem.textContent = answer.detail ?? "Couldn't open the folder picker.";
    else if (answer.path) {
      box.value = answer.path;
      check();
    }
  });
  save.addEventListener("click", async () => {
    save.disabled = true;
    const answer = await send("/api/settings/library-root", { path: box.value });
    if (!answer.ok) {
      problem.textContent = answer.detail ?? "Couldn't save the Library Root.";
      return;
    }
    show(answer);
    box.value = "";
    clearMessages();
  });

  function show({ library_root, saved_library_root, can_browse, background }) {
    backgroundMode.hidden = !background;
    inUse.textContent = library_root;
    pending.hidden = !saved_library_root;
    pending.textContent = saved_library_root
      ? `Saved. Close and reopen Local Book Reader to open the Library at ${saved_library_root}.`
      : "";
    browse.hidden = !can_browse;
  }

  // Before a check, or with nothing to check: nothing to say, and nothing to save.
  function clearMessages() {
    problem.textContent = "";
    warning.textContent = "";
    save.disabled = true;
  }

  async function check() {
    const mine = ++checks;
    clearMessages();
    if (!box.value.trim()) return;
    const checked = await fetchJson(`/api/settings/library-root/check?path=${encodeURIComponent(box.value)}`);
    if (mine !== checks) return;
    if (!checked) {
      problem.textContent = "Couldn't reach the reader.";
      return;
    }
    problem.textContent = checked.problem ?? "";
    warning.textContent = checked.warning ?? "";
    save.disabled = Boolean(checked.problem);
  }

  async function open() {
    ++checks;
    box.value = "";
    clearMessages();
    if (!dialog.open) dialog.showModal();
    const now = await fetchJson("/api/settings");
    if (now) show(now);
    else problem.textContent = "Couldn't reach the reader.";
  }

  return { open };
}

async function fetchJson(url) {
  try {
    const response = await fetch(url);
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

// POSTs to a settings route; the answer's JSON, with ok, and detail if refused.
async function send(url, body) {
  try {
    const response = await fetch(url, {
      method: "POST",
      headers: body ? { ...OURS, "Content-Type": "application/json" } : OURS,
      body: body ? JSON.stringify(body) : undefined,
    });
    const answer = await response.json().catch(() => ({}));
    return { ...answer, ok: response.ok };
  } catch {
    return { ok: false, detail: "Couldn't reach the reader." };
  }
}
