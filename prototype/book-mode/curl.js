// PROTOTYPE, throwaway. Variant A: our own page curl. A turning leaf is a grid bent around a
// cylinder whose axis is the fold line; the pages under it get the leaf's shadow.
//
// Coordinates are in CSS pixels from the spine's top, x towards the leaf's free edge and y
// down. A backward turn in two-page layout is the same maths mirrored (dir = -1); in
// one-page layout it is the forward turn of the previous leaf, run in reverse.

const VERTEX = `#version 300 es
in vec2 grid;
uniform vec2 size, fold, normal, origin, viewport;
uniform float radius, dir, leaf, x0;
out vec2 uv;
out vec2 world;
out float theta;
const float PI = 3.14159265;
void main() {
  vec2 p = vec2(x0 + grid.x * size.x, grid.y * size.y);
  float z = 0.0;
  theta = 0.0;
  if (leaf > 0.5) {
    float d = dot(p - fold, normal);
    if (d > 0.0) {
      if (d < PI * radius) {
        theta = d / radius;
        p -= normal * (d - radius * sin(theta));
        z = radius * (1.0 - cos(theta));
      } else {
        theta = PI;
        p -= normal * (2.0 * d - PI * radius);
        z = 2.0 * radius + 0.5;
      }
    }
  }
  uv = grid;
  world = p;
  vec2 screen = origin + vec2(p.x * dir, p.y);
  vec2 centre = viewport * 0.5;
  screen = centre + (screen - centre) * (1.0 + z / 2600.0);
  vec2 clip = screen / viewport * 2.0 - 1.0;
  gl_Position = vec4(clip.x, -clip.y, -z / 2000.0 - leaf * 0.001, 1.0);
}`;

const FRAGMENT = `#version 300 es
precision highp float;
in vec2 uv;
in vec2 world;
in float theta;
uniform sampler2D front, back;
uniform vec2 size, fold, normal;
uniform float radius, dir, leaf, strength, blankBack, gutter, x0, shadows;
out vec4 colour;
const float PI = 3.14159265;
void main() {
  // u runs left to right on screen for whichever side of the paper is showing.
  float fromSpine = x0 + uv.x * size.x;
  bool leftOfSpine = fromSpine * dir < 0.0;
  float u = leaf > 0.5 ? (dir > 0.0 ? uv.x : 1.0 - uv.x)
                       : (leftOfSpine ? 1.0 - abs(fromSpine) / size.x : abs(fromSpine) / size.x);
  bool reverse = leaf > 0.5 && theta > PI * 0.5;
  vec3 c;
  if (!reverse) c = texture(front, vec2(u, uv.y)).rgb;
  else if (blankBack > 0.5) c = mix(vec3(0.97, 0.95, 0.90), texture(front, vec2(u, uv.y)).rgb, 0.08);
  else c = texture(back, vec2(1.0 - u, uv.y)).rgb;

  if (leaf > 0.5) {
    float bend = sin(theta);
    c *= 1.0 - (reverse ? 0.22 : 0.34) * bend * bend;
    c += 0.05 * pow(bend, 8.0) * float(reverse);
  } else if (shadows > 0.5) {
    float d = dot(world - fold, normal);
    float dark = 0.0;
    if (d > 0.0) {
      if (world.x >= 0.0) dark = 0.42 * exp(-d / (radius * 1.6 + 14.0));
    } else {
      // where on the leaf the flap above this spot came from, and how far off it that is
      vec2 source = world + normal * (PI * radius - 2.0 * d);
      vec2 off = max(max(-source, source - size), 0.0);
      dark = 0.34 * exp(-length(off) / (radius * 0.7 + 9.0));
    }
    c *= 1.0 - dark * strength;
  }
  c *= 1.0 - gutter * 0.28 * exp(-abs(fromSpine) / (size.x * 0.035));
  colour = vec4(c, 1.0);
}`;

const UNIFORMS = "size fold normal origin viewport radius dir leaf x0 front back strength blankBack gutter shadows".split(" ");

export async function createCurl({ stage, layout, pages, page, sound, options, stats, bitmap, prune, onPage }) {
  const { w, h, spread, dpr } = layout;
  const canvas = document.createElement("canvas");
  canvas.className = "curl";
  stage.append(canvas);
  canvas.width = stage.clientWidth * dpr;
  canvas.height = stage.clientHeight * dpr;
  const gl = canvas.getContext("webgl2", { antialias: true });
  const program = link(gl);
  const at = Object.fromEntries(UNIFORMS.map((name) => [name, gl.getUniformLocation(program, name)]));
  const quad = mesh(gl, program, 1, 1);
  const sheet = mesh(gl, program, 120, 80);
  const textures = new Map();
  // Whole pixels, or the text at rest is resampled and blurs.
  const origin = {
    x: Math.round((stage.clientWidth - (spread ? 0 : w)) / 2),
    y: Math.round((stage.clientHeight - h) / 2),
  };

  const toSpread = (number) => Math.floor(number / 2); // two pages: spread i shows 2i and 2i+1
  let position = spread ? toSpread(page) : page;
  const last = spread ? toSpread(pages) : pages;
  let turn = null; // { dir, target, leafFront, leafBack, statics, corner, at, ... }
  let frame = null;
  let preparing = false;
  let destroyed = false;

  async function texture(number) {
    if (textures.has(number)) return textures.get(number);
    const image = await bitmap(number);
    if (!image || destroyed) return null;
    if (textures.has(number)) return textures.get(number);
    const made = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, made);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    textures.set(number, made);
    return made;
  }

  const shown = (at_) => (spread ? [at_ * 2, at_ * 2 + 1] : [at_]);

  // Draw the neighbours ahead of time, and forget pages further off.
  async function prefetch() {
    const step = spread ? 2 : 1;
    const first = shown(position)[0] - step;
    const end = shown(position).at(-1) + step;
    prune(first, end);
    for (const [number, made] of textures) {
      if (number < first || number > end) {
        gl.deleteTexture(made);
        textures.delete(number);
      }
    }
    for (let number = first; number <= end; number += 1) await texture(number);
  }

  // What a turn from `position` needs: the leaf's two sides and the pages left lying.
  async function prepare(dir) {
    const target = position + dir;
    if (target < (spread ? 0 : 1) || target > last) return null;
    let numbers;
    if (spread) {
      const [left, right] = shown(position);
      numbers = dir > 0
        ? { front: right, back: right + 1, left, right: right + 2 }
        : { front: left, back: left - 1, left: left - 2, right };
    } else {
      numbers = dir > 0 ? { front: position, right: position + 1 } : { front: target, right: position };
    }
    const entries = await Promise.all(Object.entries(numbers).map(async ([k, n]) => [k, await texture(n)]));
    return { dir, target, side: spread ? dir : 1, reverse: !spread && dir < 0, ...Object.fromEntries(entries) };
  }

  // Where the dragged corner is when the leaf lies flat, and when it is fully turned.
  const home = (t) => ({ x: w, y: t.cornerY });
  const away = (t) => ({ x: -w, y: t.cornerY });
  const progressOf = (t) => Math.min(Math.max((w - t.at.x) / (2 * w), 0), 1);

  function foldOf(t) {
    const corner = home(t);
    let dx = corner.x - t.at.x;
    let dy = corner.y - t.at.y;
    const length = Math.hypot(dx, dy);
    if (length < 0.5) return { fold: { x: w * 4, y: 0 }, normal: { x: 1, y: 0 }, radius: 1, strength: 0 };
    dx /= length;
    dy /= length;
    const progress = progressOf(t);
    const radius = Math.max(w * 0.13 * Math.sin(Math.PI * Math.pow(progress, 0.8)), 0.001);
    // Keep the paper attached: the fold may not pass the spine.
    const spineMost = Math.min(dx * corner.x + dy * corner.y, dx * corner.x + dy * (corner.y - h));
    const along = Math.min((length + Math.PI * radius) / 2, spineMost);
    return {
      fold: { x: corner.x - dx * along, y: corner.y - dy * along },
      normal: { x: dx, y: dy },
      radius,
      strength: Math.sqrt(Math.max(Math.sin(Math.PI * progress), 0)),
    };
  }

  // A corner can only go as far as the paper reaches from the spine.
  function constrain(t, point) {
    let { x, y } = point;
    for (const [spineY, reach] of [[t.cornerY, w], [h - t.cornerY, Math.hypot(w, h)]]) {
      const distance = Math.hypot(x, y - spineY);
      if (distance > reach) {
        x = (x * reach) / distance;
        y = spineY + ((y - spineY) * reach) / distance;
      }
    }
    return { x, y };
  }

  function draw() {
    if (destroyed) return;
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.enable(gl.DEPTH_TEST);
    gl.useProgram(program);
    const dir = turn?.side ?? 1;
    const fold = turn ? foldOf(turn) : { fold: { x: w * 4, y: 0 }, normal: { x: 1, y: 0 }, radius: 1, strength: 0 };
    gl.uniform2f(at.size, w, h);
    gl.uniform2f(at.viewport, stage.clientWidth, stage.clientHeight);
    gl.uniform2f(at.origin, origin.x, origin.y);
    gl.uniform2f(at.fold, fold.fold.x, fold.fold.y);
    gl.uniform2f(at.normal, fold.normal.x, fold.normal.y);
    gl.uniform1f(at.radius, fold.radius);
    gl.uniform1f(at.strength, fold.strength);
    gl.uniform1f(at.gutter, spread ? 1 : 0);
    gl.uniform1i(at.front, 0);
    gl.uniform1i(at.back, 1);

    // The pages lying flat. `x0` is the page's inner edge measured from the spine, in the
    // turning direction: the side the leaf leaves is 0, the side it lands on is -w.
    const numbers = shown(position);
    let right = textures.get(numbers.at(-1));
    let left = spread ? textures.get(numbers[0]) : null;
    if (turn) {
      right = turn.right;
      left = spread ? turn.left : null;
    }
    const flat = (made, onScreenRight) => {
      if (!made) return;
      const lifting = onScreenRight === dir > 0;
      bind(made, made);
      gl.uniform1f(at.dir, dir);
      gl.uniform1f(at.leaf, 0);
      gl.uniform1f(at.x0, lifting ? 0 : -w);
      gl.uniform1f(at.shadows, turn ? 1 : 0);
      quad.draw();
    };
    flat(right, true);
    flat(left, false);

    if (turn?.front) {
      bind(turn.front, turn.back ?? turn.front);
      gl.uniform1f(at.dir, dir);
      gl.uniform1f(at.leaf, 1);
      gl.uniform1f(at.x0, 0);
      gl.uniform1f(at.blankBack, turn.back ? 0 : 1);
      sheet.draw();
    }
  }

  function bind(front, back) {
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, back);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, front);
  }

  // Run the dragged corner from where it is to `goal`, lifting it on the way.
  function animate(goal, duration, lift) {
    const t = turn;
    const from = { ...t.at };
    const started = performance.now();
    let previous = started;
    let worst = 0;
    t.finish = () => end(t, goal, worst);
    const step = (now) => {
      worst = Math.max(worst, now - previous);
      previous = now;
      const k = Math.min(Math.max((now - started) / duration, 0), 1);
      const eased = k < 0.5 ? 2 * k * k : 1 - (-2 * k + 2) ** 2 / 2;
      const rise = lift * Math.sin(Math.PI * eased) * (t.cornerY ? -1 : 1);
      t.at = constrain(t, { x: from.x + (goal.x - from.x) * eased, y: from.y + (goal.y - from.y) * eased + rise });
      if (k >= 1) return end(t, goal, worst);
      draw();
      frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
  }

  function end(t, goal, worst) {
    if (turn !== t) return;
    cancelAnimationFrame(frame);
    const turned = goal.x < 0;
    const completed = t.reverse ? !turned : turned;
    turn = null;
    stats.worstFrame = Math.round(worst);
    if (completed) {
      sound.land();
      position = t.target;
      onPage(Math.max(shown(position)[0], 1));
    }
    draw();
    prefetch().then(draw);
  }

  async function begin(dir, cornerY) {
    turn?.finish?.(); // a new turn doesn't wait for the last one to land
    if (preparing || turn) return null;
    preparing = true;
    const made = await prepare(dir);
    preparing = false;
    if (!made || destroyed) return null;
    made.cornerY = cornerY;
    made.at = made.reverse ? away(made) : home(made);
    return (turn = made);
  }

  async function turnPage(dir, { instant = false, cornerY = h } = {}) {
    if (instant || matchMedia("(prefers-reduced-motion: reduce)").matches) return jumpTo(position + dir);
    const t = await begin(dir, cornerY);
    if (!t) return;
    sound.lift();
    sound.swish(options.duration);
    animate(t.reverse ? home(t) : away(t), options.duration, h * 0.14);
  }

  function jumpTo(target) {
    turn?.finish?.();
    position = Math.min(Math.max(target, spread ? 0 : 1), last);
    onPage(Math.max(shown(position)[0], 1));
    return prefetch().then(draw);
  }

  // Pointer: a press that doesn't move is a click; one that moves takes hold of the leaf.
  const listening = new AbortController();
  const until = { signal: listening.signal };
  let press = null;
  const local = (event) => {
    const box = stage.getBoundingClientRect();
    return { x: event.clientX - box.left - origin.x, y: event.clientY - box.top - origin.y };
  };

  stage.addEventListener("pointerdown", (event) => {
    if (event.button !== 0 || press) return;
    stage.setPointerCapture(event.pointerId);
    const point = local(event);
    press = { id: event.pointerId, start: point, last: point, time: event.timeStamp, speed: 0, moved: false, taking: null };
  }, until);

  stage.addEventListener("pointermove", async (event) => {
    if (press?.id !== event.pointerId) return;
    const held = press;
    const point = local(event);
    const elapsed = Math.max(event.timeStamp - held.time, 1);
    held.velocity = (point.x - held.last.x) / elapsed;
    held.speed = Math.hypot(point.x - held.last.x, point.y - held.last.y) / elapsed;
    held.last = point;
    held.time = event.timeStamp;
    if (!held.moved && Math.abs(point.x - held.start.x) < 6) return;
    held.moved = true;
    if (!held.taking) {
      const dir = point.x < held.start.x ? 1 : -1;
      held.dir = dir;
      held.taking = begin(dir, held.start.y > h / 2 ? h : 0).then((t) => {
        if (t) sound.lift();
        return t;
      });
    }
    const t = await held.taking;
    if (!t || turn !== t || press !== held) return;
    const side = t.side;
    const dx = (held.last.x - held.start.x) * side;
    const dy = held.last.y - held.start.y;
    const base = t.reverse ? away(t) : home(t);
    const gain = spread ? 1.4 : 2.2; // the corner travels further than the finger must
    t.at = constrain(t, { x: Math.min(base.x + dx * gain, w), y: base.y + dy });
    sound.drag(held.speed);
    draw();
  }, until);

  const release = async (event) => {
    if (press?.id !== event.pointerId) return;
    const held = press;
    press = null;
    sound.drag(0);
    if (!held.moved) {
      if (event.type === "pointercancel") return;
      const forward = spread ? held.start.x > 0 : held.start.x > w / 3;
      return turnPage(forward ? 1 : -1, { cornerY: held.start.y > h / 2 ? h : 0 });
    }
    const t = await held.taking;
    if (!t || turn !== t) return;
    const flicked = event.timeStamp - held.time < 120 && Math.abs(held.velocity) > 0.35;
    const towardsTurned = flicked ? held.velocity * t.side < 0 : progressOf(t) > 0.5;
    const goal = event.type === "pointercancel" ? (t.reverse ? away(t) : home(t)) : towardsTurned ? away(t) : home(t);
    const left = Math.abs(goal.x - t.at.x) / (2 * w);
    const duration = Math.max(options.duration * left, 140);
    if (t.reverse ? goal.x > 0 : goal.x < 0) sound.swish(duration);
    animate(goal, duration, 0);
  };
  stage.addEventListener("pointerup", release, until);
  stage.addEventListener("pointercancel", release, until);

  await prefetch();
  draw();

  return {
    turn: turnPage,
    jump: (number) => jumpTo(spread ? toSpread(number) : number),
    destroy() {
      destroyed = true;
      cancelAnimationFrame(frame);
      listening.abort();
      gl.getExtension("WEBGL_lose_context")?.loseContext();
      canvas.remove();
    },
  };
}

function link(gl) {
  const program = gl.createProgram();
  for (const [type, source] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program));
  return program;
}

// A unit grid of columns × rows cells.
function mesh(gl, program, columns, rows) {
  const points = [];
  const indices = [];
  for (let y = 0; y <= rows; y += 1) for (let x = 0; x <= columns; x += 1) points.push(x / columns, y / rows);
  for (let y = 0; y < rows; y += 1) {
    for (let x = 0; x < columns; x += 1) {
      const i = y * (columns + 1) + x;
      indices.push(i, i + 1, i + columns + 1, i + 1, i + columns + 2, i + columns + 1);
    }
  }
  const array = gl.createVertexArray();
  gl.bindVertexArray(array);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(points), gl.STATIC_DRAW);
  const grid = gl.getAttribLocation(program, "grid");
  gl.enableVertexAttribArray(grid);
  gl.vertexAttribPointer(grid, 2, gl.FLOAT, false, 0, 0);
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint16Array(indices), gl.STATIC_DRAW);
  return {
    draw() {
      gl.bindVertexArray(array);
      gl.drawElements(gl.TRIANGLES, indices.length, gl.UNSIGNED_SHORT, 0);
    },
  };
}
