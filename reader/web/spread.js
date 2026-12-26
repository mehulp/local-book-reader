// Which pages make up each Spread. With two pages, the first stands alone on the right, as
// a cover does, and then they pair as 2–3, 4–5; with one, each page is its own Spread.

export function createSpreads(pages, two) {
  const first = two ? 0 : 1;
  const last = two ? Math.floor(pages / 2) : pages;
  const indexOf = (page) => Math.min(Math.max(two ? Math.floor(page / 2) : page, first), last);

  // The page on each side of the Spread; null where there is none. One page has no sides.
  function sides(index) {
    const real = (number) => (number >= 1 && number <= pages ? number : null);
    if (!two) return { only: real(index) };
    return { left: real(index * 2), right: real(index * 2 + 1) };
  }

  const pagesOf = (index) => Object.values(sides(index)).filter((number) => number !== null);

  return { two, first, last, indexOf, sides, pagesOf };
}
