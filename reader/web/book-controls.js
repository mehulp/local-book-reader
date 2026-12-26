// Book Mode's controls (#72): the page sound, the layout choice and full screen. They rest
// after a few seconds, and the top bar with them, so only the Book is left; moving the
// pointer brings them back, as a tap near the top edge does by touch. Leaving Book Mode and
// the Dictionary are the top bar's own buttons.

const IDLE_MS = 3000;
const TOP_EDGE = 80; // px from the top that a tap brings the controls back from
// The layout is a display preference, so kept in the browser.
const LAYOUT_KEY = "local-book-reader.book-layout";
const LAYOUTS = ["auto", "one", "two"];

// `onLayoutChange()`: the reader chose another layout().
export function createBookControls({ element, sound, onLayoutChange }) {
  const bar = element.querySelector(".book-controls");
  const soundButton = bar.querySelector(".book-sound");
  const layoutButtons = [...bar.querySelectorAll("[data-layout]")];
  const fullScreenButton = bar.querySelector(".book-full-screen");
  let layout = savedLayout();
  let listening = null; // while shown
  let timer = null;
  let tapped = false; // a tap that brings the controls back is on its way to being a click
  let filled = false; // full screen was asked for here, so leaving Book Mode ends it

  // Keys stay the page's after a control is clicked.
  bar.addEventListener("mousedown", (event) => event.preventDefault());

  const press = (button, on) => button.setAttribute("aria-pressed", String(on));
  press(soundButton, sound.isOn());
  soundButton.addEventListener("click", () => {
    sound.setOn(!sound.isOn());
    press(soundButton, sound.isOn());
  });

  const showLayout = () => layoutButtons.forEach((button) => press(button, button.dataset.layout === layout));
  showLayout();
  for (const button of layoutButtons) {
    button.addEventListener("click", () => {
      layout = button.dataset.layout;
      try {
        localStorage.setItem(LAYOUT_KEY, layout);
      } catch {
        // storage turned off: the choice lasts as long as the page
      }
      showLayout();
      onLayoutChange();
    });
  }

  fullScreenButton.hidden = !document.fullscreenEnabled;
  fullScreenButton.addEventListener("click", () => {
    if (document.fullscreenElement) return void leaveFullScreen();
    filled = true;
    // The whole page, so the Dictionary and dialogs come too.
    document.documentElement.requestFullscreen().catch((error) => console.warn("Couldn't fill the screen", error));
  });
  document.addEventListener("fullscreenchange", () => press(fullScreenButton, Boolean(document.fullscreenElement)));

  function leaveFullScreen() {
    filled = false;
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }

  const resting = () => document.body.classList.contains("book-resting");

  // Show the controls, and start the wait before they rest again.
  function wake() {
    document.body.classList.remove("book-resting");
    clearTimeout(timer);
    timer = setTimeout(rest, IDLE_MS);
  }

  function rest() {
    // Not while the Dictionary or a dialog is open.
    if (document.querySelector("dialog[open], :popover-open")) wake();
    else document.body.classList.add("book-resting");
  }

  const bringsBack = (event) => resting() && event.pointerType === "touch" && event.clientY < TOP_EDGE;

  return {
    layout: () => layout,

    // Book Mode opened.
    show() {
      listening = new AbortController();
      const until = { signal: listening.signal };
      document.body.classList.add("book-mode-open");
      window.addEventListener(
        "pointermove",
        (event) => event.pointerType !== "touch" && !event.buttons && wake(), // not while dragging a page
        until,
      );
      // Not until the tap has landed, or it could land on a button it just brought back.
      element.addEventListener(
        "click",
        () => {
          if (tapped) wake();
          tapped = false;
        },
        until,
      );
      // Closing the Dictionary hands focus back to its button, which would hold the top
      // bar in view: the keys are the page's again.
      document.addEventListener(
        "toggle",
        (event) => event.newState === "closed" && element.focus({ preventScroll: true }),
        { ...until, capture: true }, // a popover's toggle doesn't bubble
      );
      wake();
    },

    // Book Mode closed.
    hide() {
      listening?.abort();
      clearTimeout(timer);
      document.body.classList.remove("book-mode-open", "book-resting");
      if (filled) leaveFullScreen();
    },

    // Whether a press on Book Mode is meant for something else than the page: a control, or
    // closing the Dictionary.
    claims: (event) => Boolean(event.target.closest("button") || document.querySelector(":popover-open")),

    // Whether a tap that would turn a page brings the controls back instead.
    takesTap(event) {
      tapped = bringsBack(event);
      return tapped;
    },
  };
}

function savedLayout() {
  try {
    const saved = localStorage.getItem(LAYOUT_KEY);
    return LAYOUTS.includes(saved) ? saved : "auto";
  } catch {
    return "auto";
  }
}
