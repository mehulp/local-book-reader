// PROTOTYPE, throwaway: page sounds in three parts (lift, swish, landing) plus a rustle that
// follows a drag. "Synthesised" is shaped noise, a placeholder made here so nothing needs a
// licence. Recordings dropped into sounds/ are used instead: see README.md.

const VARIANTS = 8;

export function createSound() {
  let context = null;
  let synth = null;
  const sets = new Map(); // folder in sounds/ -> { lift: [], swish: [], land: [], turn: [] } of AudioBuffers
  let files = [];
  let rustle = null;
  const lastPick = new Map();
  const playing = new Set();

  const api = {
    enabled: true,
    source: "synth",

    async load() {
      files = await (await fetch("sounds.json")).json();
      return [...new Set(files.map(setOf))]; // the names to choose between
    },

    // Must first be called from a tap, click or key press (iOS).
    unlock() {
      if (!context) {
        context = new AudioContext();
        synth = makeSynth(context);
        decode();
      }
      if (context.state !== "running") context.resume();
    },

    lift: () => play("lift", 0.5),
    land: () => play("land", 0.6),
    swish(duration) {
      // A recording of a whole turn replaces the three parts.
      if (sets.get(api.source)?.turn.length) return play("turn", 0.9, duration / 1000);
      play("swish", 0.7, duration / 1000);
    },

    // `speed` is the pointer's, in pixels a millisecond; 0 silences it.
    drag(speed) {
      if (!context || !rustle) {
        if (!context || !api.enabled || !speed) return;
        const node = context.createBufferSource();
        const gain = context.createGain();
        node.buffer = synth.rustle;
        node.loop = true;
        gain.gain.value = 0;
        node.connect(gain).connect(context.destination);
        node.start();
        rustle = { node, gain };
      }
      const level = api.enabled ? Math.min(speed / 2.5, 1) * 0.5 : 0;
      const now = context.currentTime;
      rustle.gain.gain.cancelScheduledValues(now);
      rustle.gain.gain.setTargetAtTime(level, now, 0.02);
      rustle.gain.gain.setTargetAtTime(0, now + 0.06, 0.05); // a still finger is silent
    },
  };

  // Play one variant, never the same one twice running, a little different each time.
  function play(part, volume, seconds) {
    if (!context || !api.enabled) return;
    const recorded = sets.get(api.source);
    if (recorded?.turn.length && (part === "lift" || part === "land")) return;
    const own = recorded?.[part].length;
    const bank = own ? recorded[part] : synth[part];
    if (!bank?.length) return;
    let pick = Math.floor(Math.random() * bank.length);
    if (pick === lastPick.get(part)) pick = (pick + 1) % bank.length;
    lastPick.set(part, pick);
    const node = context.createBufferSource();
    const gain = context.createGain();
    node.buffer = bank[pick];
    const fit = !own && seconds ? node.buffer.duration / seconds : 1;
    node.playbackRate.value = fit * (0.93 + Math.random() * 0.14);
    gain.gain.value = volume * (0.85 + Math.random() * 0.3);
    node.connect(gain).connect(context.destination);
    // Quick turns: fade what is still sounding, so it never piles up.
    for (const old of playing) if (old.part === part) old.gain.gain.setTargetAtTime(0, context.currentTime, 0.03);
    const entry = { part, gain };
    playing.add(entry);
    node.onended = () => playing.delete(entry);
    // A whole turn that snaps late is timed by that snap, the page landing, whatever the
    // speed: start late for a slow turn, or part way into the clip for a short one. One
    // that is loudest as it begins just starts with the turn.
    const snap = part === "turn" ? loudestAt(node.buffer) : 0;
    const lead = snap > 0.2 ? seconds - snap / node.playbackRate.value : 0;
    node.start(context.currentTime + Math.max(lead, 0), Math.max(-lead, 0) * node.playbackRate.value);
  }

  function loudestAt(buffer) {
    const data = buffer.getChannelData(0);
    let at = 0;
    for (let i = 1; i < data.length; i += 1) if (Math.abs(data[i]) > Math.abs(data[at])) at = i;
    return at / buffer.sampleRate;
  }

  async function decode() {
    for (const path of files) {
      const part = path.split("/").at(-1).split(/[-_.]/)[0].toLowerCase();
      if (!["lift", "swish", "land", "turn"].includes(part)) continue;
      const data = await (await fetch(`sounds/${path.split("/").map(encodeURIComponent).join("/")}`)).arrayBuffer();
      const buffer = await context.decodeAudioData(data);
      level(buffer); // so sets can be compared at the same loudness
      if (!sets.has(setOf(path))) sets.set(setOf(path), { lift: [], swish: [], land: [], turn: [] });
      sets.get(setOf(path))[part].push(buffer);
    }
  }

  function level(buffer) {
    const channels = Array.from({ length: buffer.numberOfChannels }, (_, i) => buffer.getChannelData(i));
    const peak = channels.reduce((most, data) => data.reduce((m, v) => Math.max(m, Math.abs(v)), most), 0);
    if (peak) for (const data of channels) for (let i = 0; i < data.length; i += 1) data[i] *= 0.6 / peak;
  }

  function setOf(path) {
    return path.includes("/") ? path.split("/")[0] : "recorded";
  }

  return api;
}

function makeSynth(context) {
  const rate = context.sampleRate;

  // Noise, high- and low-passed, broken into tiny grains (paper's crackle), then shaped.
  function paper(seconds, { low, high, crackle, envelope }) {
    const buffer = context.createBuffer(1, Math.ceil(seconds * rate), rate);
    const data = buffer.getChannelData(0);
    let smooth = 0;
    let slow = 0;
    let grain = 1;
    let left = 0;
    for (let i = 0; i < data.length; i += 1) {
      const t = i / data.length;
      if (left-- <= 0) {
        grain = 1 - crackle + crackle * Math.random() ** 3 * 2.5;
        left = Math.floor(rate * (0.001 + Math.random() * 0.006));
      }
      const noise = Math.random() * 2 - 1;
      const cut = typeof high === "function" ? high(t) : high;
      smooth += (1 - Math.exp((-2 * Math.PI * cut) / rate)) * (noise - smooth);
      slow += (1 - Math.exp((-2 * Math.PI * low) / rate)) * (smooth - slow);
      data[i] = (smooth - slow) * grain * envelope(t) * 0.6;
    }
    return buffer;
  }

  const many = (make) => Array.from({ length: VARIANTS }, make);
  return {
    lift: many(() => paper(0.07 + Math.random() * 0.03, {
      low: 1800, high: 7000, crackle: 0.9, envelope: (t) => Math.min(t * 8, 1) * (1 - t) ** 2,
    })),
    swish: many(() => {
      const peak = 0.45 + Math.random() * 0.2;
      return paper(0.5, {
        low: 700,
        high: (t) => 2200 + 3800 * Math.sin(Math.PI * t),
        crackle: 0.55,
        envelope: (t) => Math.sin(Math.PI * Math.min(t / peak, 1) * 0.5) ** 2 * (t < peak ? 1 : (1 - (t - peak) / (1 - peak)) ** 1.6),
      });
    }),
    land: many(() => paper(0.11 + Math.random() * 0.05, {
      low: 120, high: (t) => 2600 * (1 - t) + 300, crackle: 0.5, envelope: (t) => Math.min(t * 40, 1) * (1 - t) ** 4,
    })),
    rustle: paper(1.5, { low: 1200, high: 5000, crackle: 0.85, envelope: () => 0.7 }),
  };
}
