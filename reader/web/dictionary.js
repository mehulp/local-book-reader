// The Dictionary (#50, ADR 0008): a popover under the top bar's "Dictionary" button, in our
// page, never inside PDF.js (ADR 0004). Type a word, press Enter, and see its definitions
// by part of speech, with examples and synonyms; a synonym looks itself up. It's offered in
// every Reader Tab, an Unreadable Book's too, and works while the Library is away: a
// lookup asks the Dictionary only.
//
// A word double-clicked or selected in the viewer (#51) opens it beside the word instead:
// below it, or above it if there's more room there, and never over it. Focus goes to the
// popover, not its search box, so a touch keyboard stays shut.
//
// The browser's own popover closes it on Esc or a click outside; a click in the viewer is
// in another document, so the window losing focus to it closes it too, as a tab switch does.

const GAP = 4; // px between the popover and what it's opened from
const MARGIN = 8; // px the popover keeps from the window's edges
const ROOMY = 200; // px below a word that's room enough, before trying above it

export function createDictionary({ toggle, popover }) {
  const form = popover.querySelector("#dictionary-form");
  const input = popover.querySelector("#dictionary-word");
  const result = popover.querySelector("#dictionary-result");
  let lookups = 0; // lookups so far; only the latest is shown
  let besideWord = false; // whether it's open beside a word, rather than under its button
  let toOpenBesideWord = false; // asked for by lookUpWord, for the opening on its way

  // Emptied and placed before it shows, so nothing typed as it opens is wiped.
  popover.addEventListener("beforetoggle", (event) => {
    if (event.newState !== "open") return;
    lookups += 1; // one still on its way is for an earlier opening
    input.value = "";
    result.replaceChildren();
    for (const side of ["top", "right", "bottom", "left", "maxHeight"]) popover.style[side] = "";
    besideWord = toOpenBesideWord;
    toOpenBesideWord = false;
    if (!besideWord) placeUnderButton();
  });
  popover.addEventListener("toggle", (event) => {
    if (event.newState === "open" && !besideWord) input.focus();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    lookUp(input.value);
  });
  window.addEventListener("resize", () => {
    if (!isOpen()) return;
    if (besideWord) close(); // the word has moved
    else placeUnderButton();
  });
  window.addEventListener("blur", () => {
    if (document.activeElement instanceof HTMLIFrameElement) close(); // into the viewer
  });

  // The active tab changed: offered for any Book, closed on the way.
  function show(book) {
    close();
    toggle.hidden = book === null;
  }

  function close() {
    if (isOpen()) popover.hidePopover();
  }

  function isOpen() {
    return popover.matches(":popover-open");
  }

  // `word` as chosen in the viewer, at `rect` in our page's coordinates.
  function lookUpWord(word, rect) {
    close();
    toOpenBesideWord = true;
    popover.showPopover();
    popover.focus(); // out of the viewer at once (the answer isn't shown yet), so Esc closes it
    placeBeside(rect);
    input.value = word;
    lookUp(word);
  }

  // Under the button, its right edge with the button's (which sits at the bar's right end),
  // and kept off the window's edge.
  function placeUnderButton() {
    const button = toggle.getBoundingClientRect();
    popover.style.right = `${Math.max(MARGIN, window.innerWidth - button.right)}px`;
    popover.style.top = `${button.bottom + GAP}px`;
  }

  // Below the word, or above it if there's more room there; it grows away from the word,
  // never past the window's edge, so however long the answer it can't cover the word.
  function placeBeside(rect) {
    const width = popover.offsetWidth;
    const left = Math.min(rect.left, window.innerWidth - width - MARGIN);
    popover.style.left = `${Math.max(MARGIN, left)}px`;
    const below = window.innerHeight - rect.bottom - GAP - MARGIN;
    const above = rect.top - GAP - MARGIN;
    if (below >= ROOMY || below >= above) {
      popover.style.top = `${rect.bottom + GAP}px`;
      popover.style.maxHeight = `min(70vh, 560px, ${below}px)`;
    } else {
      popover.style.bottom = `${window.innerHeight - rect.top + GAP}px`;
      popover.style.maxHeight = `min(70vh, 560px, ${above}px)`;
    }
  }

  async function lookUp(word) {
    const lookup = ++lookups;
    const shown = await answerFor(word);
    if (lookup !== lookups) return; // a newer lookup, or the popover closed and opened again
    result.replaceChildren(...shown);
  }

  // The server says what's wrong with a word (422) or a missing Dictionary (503).
  async function answerFor(word) {
    let response, answer;
    try {
      response = await fetch(`/api/dictionary?word=${encodeURIComponent(word)}`);
      answer = await response.json();
    } catch {
      return [message(response ? `Couldn't look that up (${response.status}).` : "Couldn't look that up.")];
    }
    if (response.status === 422 || response.status === 503) return [message(answer.detail)];
    if (!response.ok) return [message(`Couldn't look that up (${response.status}).`)];
    if (!answer.found) return [message(`No entry for “${answer.query}”.`)];
    return answer.entries.map(entryView);
  }

  function entryView(entry) {
    const section = document.createElement("section");
    section.className = "dictionary-entry";
    const heading = document.createElement("h3");
    const pos = textElement("span", "dictionary-pos", entry.pos);
    heading.append(entry.lemma, " ", pos);
    const senses = document.createElement("ol");
    senses.append(...entry.senses.map(senseView));
    section.append(heading, senses);
    return section;
  }

  function senseView(sense) {
    const item = document.createElement("li");
    item.append(textElement("p", "dictionary-definition", sense.definition));
    for (const example of sense.examples) item.append(textElement("p", "dictionary-example", `“${example}”`));
    if (sense.synonyms.length) {
      const synonyms = document.createElement("p");
      synonyms.className = "dictionary-synonyms";
      synonyms.append("Synonyms: ", ...sense.synonyms.map(synonymButton));
      item.append(synonyms);
    }
    return item;
  }

  // Looks the synonym up in place; focus goes to the answer, so a touch keyboard stays shut.
  function synonymButton(synonym) {
    const button = textElement("button", "link-button dictionary-synonym", synonym);
    button.type = "button";
    button.addEventListener("click", async () => {
      input.value = synonym;
      result.focus();
      await lookUp(synonym);
    });
    return button;
  }

  function message(text) {
    return textElement("p", "dictionary-message", text);
  }

  return { show, close, lookUpWord };
}

function textElement(tag, className, text) {
  const element = document.createElement(tag);
  element.className = className;
  element.textContent = text;
  return element;
}
