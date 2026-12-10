// What a Book's card and its row in the list (#26) both show: its Cover, its Categories,
// its page count, and a Delete button. Kept in one place so the two views can't drift.

export function coverImage(book, className) {
  const cover = document.createElement("img");
  cover.className = className;
  cover.src = book.cover_url;
  cover.alt = ""; // the Title and Author next to it say what it is
  cover.loading = "lazy";
  return cover;
}

export function categoriesText(book) {
  return book.categories.join(" · ");
}

// "Can't be opened" for an Unreadable Book; nothing when the page count isn't known yet
// (the Book couldn't be inspected so far). `bare`: the number alone, for a column.
export function pagesText(book, { bare = false } = {}) {
  if (book.unreadable) return "Can't be opened";
  if (book.page_count == null) return null;
  if (bare) return String(book.page_count);
  return book.page_count === 1 ? "1 page" : `${book.page_count} pages`;
}

// Shown on hover or focus; asks for a confirmation before anything moves (ADR 0006).
export function deleteButton(book, className, onDelete) {
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = `quiet-delete ${className}`;
  remove.textContent = "Delete";
  remove.setAttribute("aria-label", `Delete ${book.title}`);
  remove.addEventListener("click", () => onDelete(book));
  return remove;
}
