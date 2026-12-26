// The sound of a page turning (ADR 0009): one recording, timed so that its snap comes as
// the page lands, and varied a little each time. On or off is a display preference, kept in
// the browser.

const CLIP = "/static/sounds/page-turn.wav"; // "Pages that turn #8", CC0: see the README
const KEY = "local-book-reader.page-sound"; // "off", or nothing for on
const VOLUME = 0.6;

// `onReady()` runs once the clip can be played.
export function createPageSound({ onReady = () => {} } = {}) {
  let context = null;
  let clip = null; // the decoded recording
  let loading = false;
  let fetched = fetchClip(); // ahead of the first gesture, so the first turn has it
  let snap = 0; // seconds into it: its loudest moment
  let lastGain = null; // of the sound last started
  let on = savedOn();

  // The clip's bytes, or null if they couldn't be fetched.
  async function fetchClip() {
    try {
      const response = await fetch(CLIP);
      return response.ok ? await response.arrayBuffer() : null;
    } catch {
      return null;
    }
  }

  async function load() {
    loading = true;
    try {
      const bytes = (await fetched) ?? (await (fetched = fetchClip()));
      if (bytes) clip = await context.decodeAudioData(bytes.slice(0)); // decoding takes the buffer
    } catch (error) {
      console.warn("Couldn't decode the page sound", error);
    }
    loading = false;
    if (!clip) return; // the next gesture tries again
    const data = clip.getChannelData(0);
    let at = 0;
    for (let i = 1; i < data.length; i += 1) if (Math.abs(data[i]) > Math.abs(data[at])) at = i;
    snap = at / clip.sampleRate;
    onReady();
  }

  function hush() {
    lastGain?.gain.setTargetAtTime(0, context.currentTime, 0.03);
    lastGain = null;
  }

  return {
    isOn: () => on,

    // Fade what is still playing: the page it belonged to is done with.
    hush,

    setOn(next) {
      on = next;
      try {
        if (on) localStorage.removeItem(KEY);
        else localStorage.setItem(KEY, "off");
      } catch {
        // storage turned off: the choice lasts as long as the page
      }
    },

    // Must be called from a tap, click or key press: iPad Safari starts no sound otherwise.
    unlock() {
      context ??= new AudioContext();
      if (!clip && !loading) load();
      if (context.state !== "running") context.resume().catch(() => {});
    },

    // A page will land in `ms`: start late for a long turn, or part way into the clip for a
    // short one, such as the rest of a turn after a drag.
    landing(ms) {
      if (!on || !clip) return;
      const node = context.createBufferSource();
      const gain = context.createGain();
      node.buffer = clip;
      node.playbackRate.value = 0.93 + Math.random() * 0.14;
      gain.gain.value = VOLUME * (0.85 + Math.random() * 0.3);
      node.connect(gain).connect(context.destination);
      hush(); // quick turns don't pile up
      lastGain = gain;
      const lead = ms / 1000 - snap / node.playbackRate.value;
      node.start(context.currentTime + Math.max(lead, 0), Math.max(-lead, 0) * node.playbackRate.value);
    },
  };
}

function savedOn() {
  try {
    return localStorage.getItem(KEY) !== "off";
  } catch {
    return true;
  }
}
