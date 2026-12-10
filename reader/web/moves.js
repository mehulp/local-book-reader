// Moving a Book out of the Library from the page (ADR 0006): deleting it to the Library
// Root's Deleted folder, or setting a copy aside in its Duplicates folder, after a
// confirmation that names where each Book File goes; a notice with Undo; and the Moved
// Books panel, where any move whose files are still where they were moved to can be
// undone, after a reload too.
//
// `onMoved(move)` runs once a Book has moved out, `onMovedBack(move)` once it's back.
// `beforeCarryOver(bookId)` runs, and is waited for, before a Reading Position is carried
// over to that Book: its tab must be closed, or it would save its own place over it.

export function createMoves({ onMoved, onMovedBack, beforeCarryOver = async () => {} }) {
  const dialog = document.getElementById("move-dialog");
  const heading = document.getElementById("move-dialog-heading");
  const explanation = document.getElementById("move-dialog-text");
  const carryOver = document.getElementById("carry-over");
  const carryOverCheck = document.getElementById("carry-over-check");
  const carryOverText = document.getElementById("carry-over-text");
  const moveList = document.getElementById("move-list");
  const moveError = document.getElementById("move-error");
  const confirmButton = document.getElementById("move-confirm");
  const notice = document.getElementById("move-notice");
  const noticeText = document.getElementById("move-notice-text");
  const panel = document.getElementById("moved-dialog");
  const movedList = document.getElementById("moved-list");
  const movedEmpty = document.getElementById("moved-empty");
  const movedError = document.getElementById("moved-error");
  let pending = null; // { book, kind, sources, carryTo } while the confirmation is open
  let lastMove = null; // the move the notice offers to undo

  document.getElementById("move-cancel").addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    pending = null;
  });
  confirmButton.addEventListener("click", confirm);
  document.getElementById("move-notice-undo").addEventListener("click", () => lastMove && undo(lastMove));
  document.getElementById("move-notice-dismiss").addEventListener("click", hideNotice);
  document.getElementById("moved-books").addEventListener("click", showPanel);
  document.getElementById("moved-close").addEventListener("click", () => panel.close());

  const askToDelete = (book) => ask(book, DELETE);
  const askToSetAside = (book) => ask(book, SET_ASIDE);

  // Ask where the Book's files would go, and show that for confirmation.
  async function ask(book, kind) {
    const answer = await request(kind.plan(book));
    heading.textContent = kind.heading(book);
    explanation.textContent = kind.explanation;
    confirmButton.textContent = kind.confirm;
    moveError.textContent = answer.ok ? "" : answer.detail;
    const moves = answer.ok ? answer.body.moves : [];
    moveList.replaceChildren(...moves.map(moveItem));
    const offer = answer.ok ? answer.body.carry_over ?? null : null;
    carryOver.hidden = offer === null;
    carryOverCheck.checked = false; // only ever when asked: pages may not line up
    if (offer) carryOverText.textContent = `Carry my place (page ${offer.locator.value}) over to the copy I'm keeping`;
    confirmButton.disabled = !answer.ok;
    pending = { book, kind, sources: moves.map((move) => move.from), carryTo: offer?.book_id ?? null };
    if (!dialog.open) dialog.showModal();
  }

  async function confirm() {
    if (!pending) return;
    const { book, kind, sources, carryTo } = pending;
    confirmButton.disabled = true;
    const body = { from: sources };
    if (kind === SET_ASIDE) body.carry_over_to = carryTo && carryOverCheck.checked ? carryTo : null;
    if (body.carry_over_to) await beforeCarryOver(body.carry_over_to);
    const answer = await request(kind.move(book), body);
    confirmButton.disabled = false;
    if (!answer.ok) {
      moveError.textContent = answer.detail;
      return;
    }
    dialog.close();
    showNotice(answer.body.move, body.carry_over_to && !answer.body.carried_over);
    onMoved(answer.body.move);
  }

  async function undo(move, errorLine = null) {
    const answer = await request(`/api/moves/${move.action_id}/undo`, {});
    if (!answer.ok) {
      if (errorLine) errorLine.textContent = answer.detail;
      else noticeText.textContent = answer.detail;
      return false;
    }
    if (lastMove?.action_id === move.action_id) hideNotice();
    onMovedBack(answer.body.move);
    return true;
  }

  function showNotice(move, notCarried = false) {
    lastMove = move;
    noticeText.textContent =
      `Moved ${move.title} to ${move.folder}.` +
      (notCarried ? " Your place wasn't carried over: the copy you kept has been started." : "");
    notice.hidden = false;
  }

  function hideNotice() {
    lastMove = null;
    notice.hidden = true;
  }

  async function showPanel() {
    movedError.textContent = "";
    await fillPanel();
    if (!panel.open) panel.showModal();
  }

  async function fillPanel() {
    const answer = await request("/api/moves");
    if (!answer.ok) {
      movedError.textContent = answer.detail;
      return;
    }
    movedList.replaceChildren(...answer.body.moves.map(movedItem));
    movedEmpty.hidden = answer.body.moves.length > 0;
  }

  function movedItem(move) {
    const title = document.createElement("strong");
    title.textContent = move.title;
    const when = document.createElement("span");
    when.className = "moved-when";
    when.textContent = ` moved to ${move.folder}, ${new Date(move.moved_at).toLocaleString()}`;
    const paths = document.createElement("span");
    paths.className = "moved-paths";
    for (const { from, to } of move.moves) {
      const line = document.createElement("span");
      line.textContent = `${from} → ${to}`;
      paths.append(line);
    }
    const button = document.createElement("button");
    button.type = "button";
    button.className = "rescan";
    button.textContent = "Undo";
    button.setAttribute("aria-label", `Undo moving ${move.title}`);
    button.addEventListener("click", async () => {
      button.disabled = true;
      if (await undo(move, movedError)) await fillPanel();
      else button.disabled = false;
    });
    const item = document.createElement("li");
    item.append(title, when, paths, button);
    return item;
  }

  return { askToDelete, askToSetAside };
}

const DELETE = {
  plan: (book) => `/api/books/${book.book_id}/deletion`,
  move: (book) => `/api/books/${book.book_id}/delete`,
  heading: (book) => `Delete ${book.title}?`,
  explanation:
    "Its Book Files move to the Deleted folder in the Library Root, where you can empty them out yourself. " +
    "Nothing is deleted for good, and you can undo this.",
  confirm: "Move to Deleted",
};

const SET_ASIDE = {
  plan: (book) => `/api/books/${book.book_id}/set-aside`,
  move: (book) => `/api/books/${book.book_id}/set-aside`,
  heading: (book) => `Move ${book.title} to Duplicates?`,
  explanation:
    "This copy's Book Files move to the Duplicates folder in the Library Root, where you can empty them out " +
    "yourself. Nothing is deleted for good, and you can undo this.",
  confirm: "Move to Duplicates",
};

function moveItem(move) {
  const item = document.createElement("li");
  item.textContent = `${move.from} → ${move.to}`;
  return item;
}

// GET without a body, POST with one. Says what went wrong in words for the reader.
async function request(url, body) {
  try {
    const response = await fetch(
      url,
      body === undefined
        ? undefined
        : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
    );
    const answer = await response.json().catch(() => ({}));
    if (response.ok) return { ok: true, body: answer };
    return { ok: false, detail: answer.detail ?? `Something went wrong (HTTP ${response.status}).` };
  } catch (error) {
    return { ok: false, detail: `The reader couldn't be reached (${error.message}).` };
  }
}
