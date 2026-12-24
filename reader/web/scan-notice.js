// The message a Rescan leaves on the Shelf: the Titles of the Books it added, until closed (#65).

// `element` holds `heading`, a `list` and a `closeButton`. `show(titles)` replaces any
// message already there.
export function createScanNotice({ element, heading, list, closeButton }) {
  closeButton.addEventListener("click", () => {
    element.hidden = true;
  });

  return {
    show(titles) {
      heading.textContent =
        titles.length === 0 ? "No new Books found." : `${titles.length} ${titles.length === 1 ? "Book" : "Books"} added`;
      list.replaceChildren(
        ...titles.map((title) => {
          const item = document.createElement("li");
          item.textContent = title;
          return item;
        }),
      );
      list.hidden = titles.length === 0;
      element.hidden = false;
    },
  };
}
