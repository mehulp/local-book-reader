// The shape of a turning page (ADR 0009): where its dragged corner is, and the fold that
// puts it there. A leaf is bent round a cylinder whose axis is the fold line.
//
// Coordinates are in CSS px from the top of the spine, x towards the leaf's free edge and
// y down, with `w` and `h` a page's size.

const CURL = 0.13; // the cylinder's radius at its largest, in page widths

export function createLeaf(w, h, cornerY) {
  const home = { x: w, y: cornerY }; // the leaf lying where it started
  const turned = { x: -w, y: cornerY }; // fully turned over

  const progressAt = (corner) => Math.min(Math.max((w - corner.x) / (2 * w), 0), 1);

  // A corner can only go as far as the paper reaches from the spine.
  function constrain({ x, y }) {
    for (const [spineY, reach] of [[cornerY, w], [h - cornerY, Math.hypot(w, h)]]) {
      const distance = Math.hypot(x, y - spineY);
      if (distance > reach) {
        x = (x * reach) / distance;
        y = spineY + ((y - spineY) * reach) / distance;
      }
    }
    return { x, y };
  }

  // The fold that carries the corner to `corner`: a point on its line, the normal towards
  // what is folded over, the cylinder's radius, and how strong the shadows are.
  function foldAt(corner) {
    let dx = home.x - corner.x;
    let dy = home.y - corner.y;
    const length = Math.hypot(dx, dy);
    if (length < 0.5) return FLAT(w);
    dx /= length;
    dy /= length;
    const progress = progressAt(corner);
    const radius = Math.max(w * CURL * Math.sin(Math.PI * progress ** 0.8), 0.001);
    // Keep the paper attached: the fold may not pass the spine.
    const spineMost = Math.min(dx * home.x + dy * home.y, dx * home.x + dy * (home.y - h));
    const along = Math.min((length + Math.PI * radius) / 2, spineMost);
    return {
      point: { x: home.x - dx * along, y: home.y - dy * along },
      normal: { x: dx, y: dy },
      radius,
      strength: Math.sqrt(Math.max(Math.sin(Math.PI * progress), 0)),
    };
  }

  return { home, turned, progressAt, constrain, foldAt };
}

// No fold in reach of the page: it lies flat.
export const FLAT = (w) => ({ point: { x: w * 4, y: 0 }, normal: { x: 1, y: 0 }, radius: 1, strength: 0 });
