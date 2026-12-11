// Marking a Book Finished, or clearing the mark (#35). Finished is the one Reading Status
// set by hand; the server works out Not started and Reading.

// Resolves to the Book's Reading Status now; rejects if the server refused.
export async function setFinished(bookId, finished) {
  const response = await fetch(`/api/books/${encodeURIComponent(bookId)}/finished`, {
    method: finished ? "PUT" : "DELETE",
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return (await response.json()).reading_status;
}
