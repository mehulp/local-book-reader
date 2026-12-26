// Draws a turning page in WebGL (ADR 0009): a grid bent round the fold's cylinder, over the
// pages it leaves lying, which get its shadow. Its canvas shows only while a page turns; at
// rest, Book Mode draws the pages itself. Null where there is no WebGL.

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
uniform float radius, dir, leaf, strength, blankBack, gutter, x0;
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
  else if (blankBack > 0.5) c = mix(vec3(0.97, 0.96, 0.93), texture(front, vec2(u, uv.y)).rgb, 0.08);
  else c = texture(back, vec2(1.0 - u, uv.y)).rgb;

  if (leaf > 0.5) {
    float bend = sin(theta);
    c *= 1.0 - (reverse ? 0.22 : 0.34) * bend * bend;
    c += 0.05 * pow(bend, 8.0) * float(reverse);
  } else {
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
  // The gutter's shadow; book-mode.js's shadeGutter draws the same on the resting pages.
  c *= 1.0 - gutter * 0.28 * exp(-abs(fromSpine) / (size.x * 0.035));
  colour = vec4(c, 1.0);
}`;

const UNIFORMS = "size fold normal origin viewport radius dir leaf x0 front back strength blankBack gutter".split(" ");

export function createCurl(element) {
  const canvas = document.createElement("canvas");
  canvas.className = "book-curl";
  canvas.hidden = true;
  canvas.setAttribute("aria-hidden", "true");
  const gl = canvas.getContext("webgl2", { antialias: true });
  if (!gl) return null;
  const program = link(gl);
  if (!program) return null; // pages then change at once
  element.append(canvas);

  const at = Object.fromEntries(UNIFORMS.map((name) => [name, gl.getUniformLocation(program, name)]));
  const page = mesh(gl, program, 1, 1);
  const sheet = mesh(gl, program, 120, 80);
  const textures = new Map(); // picture (a canvas) -> texture
  let place = null; // { w, h, two, origin, viewport }
  let lost = false;
  canvas.addEventListener("webglcontextlost", () => {
    lost = true;
    canvas.hidden = true;
  });

  function texture(picture) {
    let made = textures.get(picture);
    if (made) return made;
    made = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, made);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, picture);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
    textures.set(picture, made);
    return made;
  }

  function bind(front, back) {
    const [first, second] = [texture(front), texture(back)];
    gl.activeTexture(gl.TEXTURE1);
    gl.bindTexture(gl.TEXTURE_2D, second);
    gl.activeTexture(gl.TEXTURE0);
    gl.bindTexture(gl.TEXTURE_2D, first);
  }

  return {
    usable: () => !lost && place !== null,

    // Where the pages are: `origin` is the top of the spine, in CSS px.
    layout({ w, h, two, ratio, origin, viewport }) {
      place = { w, h, two, origin, viewport };
      canvas.width = Math.round(viewport.width * ratio);
      canvas.height = Math.round(viewport.height * ratio);
    },

    // Keep the textures of these pictures only, made ready before they are needed.
    prepare(pictures) {
      if (lost) return;
      for (const [picture, made] of textures) {
        if (!pictures.includes(picture)) {
          gl.deleteTexture(made);
          textures.delete(picture);
        }
      }
      pictures.forEach(texture);
    },

    // A leaf with `front` and `back` (blank if missing) folded at `fold`, over the `left`
    // and `right` pages. `dir` is -1 for the same shape mirrored about the spine.
    draw({ front, back, left, right }, fold, dir) {
      if (lost) return;
      const { w, h, two, origin, viewport } = place;
      gl.viewport(0, 0, canvas.width, canvas.height);
      gl.clearColor(0, 0, 0, 0);
      gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
      gl.enable(gl.DEPTH_TEST);
      gl.useProgram(program);
      gl.uniform2f(at.size, w, h);
      gl.uniform2f(at.viewport, viewport.width, viewport.height);
      gl.uniform2f(at.origin, origin.x, origin.y);
      gl.uniform2f(at.fold, fold.point.x, fold.point.y);
      gl.uniform2f(at.normal, fold.normal.x, fold.normal.y);
      gl.uniform1f(at.radius, fold.radius);
      gl.uniform1f(at.strength, fold.strength);
      gl.uniform1f(at.gutter, two ? 1 : 0);
      gl.uniform1f(at.dir, dir);
      gl.uniform1i(at.front, 0);
      gl.uniform1i(at.back, 1);

      // The pages lying flat. x0 is a page's inner edge from the spine, in the turning
      // direction: 0 on the side the leaf leaves, -w on the side it lands on.
      gl.uniform1f(at.leaf, 0);
      for (const [picture, onScreenRight] of [[right, true], [left, false]]) {
        if (!picture) continue;
        bind(picture, picture);
        gl.uniform1f(at.x0, onScreenRight === dir > 0 ? 0 : -w);
        page.draw();
      }
      if (front) {
        bind(front, back ?? front);
        gl.uniform1f(at.leaf, 1);
        gl.uniform1f(at.x0, 0);
        gl.uniform1f(at.blankBack, back ? 0 : 1);
        sheet.draw();
      }
      canvas.hidden = false;
    },

    hide() {
      canvas.hidden = true;
    },

    close() {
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
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) console.warn(gl.getShaderInfoLog(shader));
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (gl.getProgramParameter(program, gl.LINK_STATUS)) return program;
  console.warn(gl.getProgramInfoLog(program));
  return null;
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
