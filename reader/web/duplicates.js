// The Duplicates view (#23): every set of Books sharing a Title and Author, and for a
// chosen set its Books side by side, with the facts that tell them apart, a suggestion,
// and for each Book Open and Move to Duplicates. The facts are worked out only when a
// set is opened, and each Book's appear as soon as they're known: a large Book takes a
// while.

const FACT_ROWS = [
  ["Size", (facts) => megabytes(facts.size)],
  ["Pages", (facts) => String(facts.page_count)],
  ["Pages are", (facts) => (facts.kind === "scan" ? "Scanned pictures" : "Text")],
  ["Scan resolution", (facts) => (facts.scan_dpi ? `${facts.scan_dpi} dpi` : "—")],
  ["Text", (facts) => `${facts.text_chars.toLocaleString()} characters`],
  ["Bookmarks", (facts) => String(facts.bookmarks)],
];

export function createDuplicates({ moves, openBook }) {
  const dialog = document.getElementById("duplicates-dialog");
  const listView = document.getElementById("duplicate-list-view");
  const setList = document.getElementById("duplicate-sets");
  const empty = document.getElementById("duplicates-empty");
  const comparisonView = document.getElementById("comparison-view");
  const comparisonHeading = document.getElementById("comparison-heading");
  const suggestionLine = document.getElementById("suggestion");
  const table = document.getElementById("comparison-table");
  const error = document.getElementById("duplicates-error");
  let shown = 0; // views shown so far: only the latest one's answers are used

  document.getElementById("duplicates").addEventListener("click", show);
  document.getElementById("duplicates-close").addEventListener("click", () => dialog.close());
  document.getElementById("comparison-back").addEventListener("click", showSets);

  async function show() {
    if (!dialog.open) dialog.showModal();
    await showSets();
  }

  // After a move: the sets as they are now, if the view is open.
  function refresh() {
    if (dialog.open) showSets();
  }

  async function showSets() {
    const view = ++shown;
    const sets = await getJson("/api/duplicates");
    if (view !== shown || !sets) return;
    comparisonView.hidden = true;
    listView.hidden = false;
    setList.replaceChildren(...sets.sets.map(setItem));
    empty.hidden = sets.sets.length > 0;
  }

  function setItem(found) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "link-button";
    button.textContent = [found.title, found.author, `${found.books.length} copies`].filter(Boolean).join(" · ");
    button.addEventListener("click", () => compare(found));
    const item = document.createElement("li");
    item.append(button);
    return item;
  }

  async function compare(found) {
    const view = ++shown;
    listView.hidden = true;
    comparisonView.hidden = false;
    comparisonHeading.textContent = [found.title, found.author].filter(Boolean).join(" · ");
    suggestionLine.textContent = "Comparing…";
    const plans = await Promise.all(found.books.map((book) => getJson(`/api/books/${book.book_id}/set-aside`)));
    if (view !== shown) return;
    // Each Book is named by where its first Book File is: they all share a Title.
    const places = found.books.map((book, i) => plans[i]?.moves[0]?.from ?? book.title);
    buildTable(found.books, places);
    await Promise.all(
      found.books.map(async (book, column) => {
        const facts = await getJson(`/api/books/${book.book_id}/facts`);
        if (view === shown && facts) fillColumn(column, facts);
      }),
    );
    if (view !== shown) return;
    const query = new URLSearchParams(found.books.map((book) => ["book_id", book.book_id]));
    const suggestion = await getJson(`/api/duplicates/suggestion?${query}`);
    if (view !== shown || !suggestion) return;
    const keep = found.books.findIndex((book) => book.book_id === suggestion.keep);
    suggestionLine.textContent = keep >= 0 ? `Keep ${places[keep]}. ${suggestion.reason}` : suggestion.reason;
    table.querySelectorAll("th[data-column]").forEach((cell) => {
      cell.classList.toggle("suggested", Number(cell.dataset.column) === keep);
    });
  }

  function buildTable(books, places) {
    const head = document.createElement("tr");
    head.append(document.createElement("td"));
    books.forEach((book, column) => {
      const cell = document.createElement("th");
      cell.scope = "col";
      cell.dataset.column = String(column);
      const cover = document.createElement("img");
      cover.className = "comparison-cover";
      cover.src = book.cover_url;
      cover.alt = "";
      const place = document.createElement("span");
      place.className = "comparison-place";
      place.textContent = places[column];
      cell.append(cover, place);
      head.append(cell);
    });
    const rows = FACT_ROWS.map(([label]) => factRow(label, books.length));
    const actions = document.createElement("tr");
    actions.append(document.createElement("td"));
    books.forEach((book, column) => {
      const open = actionButton("Open", `Open ${places[column]}`, () => {
        dialog.close();
        openBook(book);
      });
      const move = actionButton("Move to Duplicates", `Move ${places[column]} to Duplicates`, () =>
        moves.askToSetAside(book),
      );
      const cell = document.createElement("td");
      cell.append(open, move);
      actions.append(cell);
    });
    table.replaceChildren(head, ...rows, actions);
  }

  function factRow(label, columns) {
    const row = document.createElement("tr");
    const heading = document.createElement("th");
    heading.scope = "row";
    heading.textContent = label;
    row.append(heading);
    for (let i = 0; i < columns; i++) {
      const cell = document.createElement("td");
      cell.textContent = "…";
      row.append(cell);
    }
    return row;
  }

  function fillColumn(column, facts) {
    FACT_ROWS.forEach(([, show], row) => {
      const cell = table.rows[row + 1].cells[column + 1];
      cell.textContent = facts.unreadable ? (row === 0 ? "Can't be opened" : "—") : show(facts);
    });
  }

  async function getJson(url) {
    try {
      const response = await fetch(url);
      const body = await response.json().catch(() => ({}));
      if (response.ok) return body;
      error.textContent = body.detail ?? `Something went wrong (HTTP ${response.status}).`;
    } catch (failure) {
      error.textContent = `The reader couldn't be reached (${failure.message}).`;
    }
    return null;
  }

  return { refresh };
}

function actionButton(text, label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "rescan";
  button.textContent = text;
  button.setAttribute("aria-label", label);
  button.addEventListener("click", onClick);
  return button;
}

function megabytes(bytes) {
  return bytes >= 1024 * 1024 ? `${(bytes / (1024 * 1024)).toFixed(1)} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
