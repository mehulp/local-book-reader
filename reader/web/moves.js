// Moving a Book out of the Library from the page (ADR 0006): deleting it to the Library
// Root's Deleted folder after a confirmation that names where each Book File goes, a
// notice with Undo, and the Moved Books panel, where any move whose files are still
// where they were moved to can be undone, after a reload too.
//
// `onMoved(move)` runs once a Book has moved out, `onMovedBack(move)` once it's back.

export function createMoves({ onMoved, onMovedBack }) {
  const dialog = document.getElementById("move-dialog");
  const heading = document.getElementById("move-dialog-heading");
  const moveList = document.getElementById("move-list");
  const moveError = document.getElementById("move-error");
  const confirmButton = document.getElementById("move-confirm");
  const notice = document.getElementById("move-notice");
  const noticeText = document.getElementById("move-notice-text");
  const panel = document.getElementById("moved-dialog");
  const movedList = document.getElementById("moved-list");
  const movedEmpty = document.getElementById("moved-empty");
  const movedError = document.getElementById("moved-error");
  let pending = null; // { book, sources } while the confirmation is open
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

  // Ask where the Book's files would go, and show that for confirmation.
  async function askToDelete(book) {
    const answer = await request(`/api/books/${book.book_id}/deletion`);
    heading.textContent = `Delete ${book.title}?`;
    moveError.textContent = answer.ok ? "" : answer.detail;
    const moves = answer.ok ? answer.body.moves : [];
    moveList.replaceChildren(...moves.map(moveItem));
    confirmButton.disabled = !answer.ok;
    pending = { book, sources: moves.map((move) => move.from) };
    if (!dialog.open) dialog.showModal();
  }

  async function confirm() {
    if (!pending) return;
    const { book, sources } = pending;
    confirmButton.disabled = true;
    const answer = await request(`/api/books/${book.book_id}/delete`, { from: sources });
    confirmButton.disabled = false;
    if (!answer.ok) {
      moveError.textContent = answer.detail;
      return;
    }
    dialog.close();
    showNotice(answer.body.move);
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

  function showNotice(move) {
    lastMove = move;
    noticeText.textContent = `Moved ${move.title} to ${move.folder}.`;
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

  return { askToDelete };
}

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
