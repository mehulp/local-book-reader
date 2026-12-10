// Tells the server the UI is still here, about every 15 s; it stops after a minute of
// silence. A worker, because a window hidden for a while has its own timers slowed to
// once a minute, which would cut it too fine. Each answer goes back to the page: whether
// the server was reached, and whether the Library is still there. The page asks for a
// beat at once by sending any message (when its window is shown again, say).

const EVERY_MS = 15000;

async function beat() {
  let answer;
  try {
    const response = await fetch("/api/heartbeat", { method: "POST" });
    answer = { reached: true, ...(response.ok ? await response.json() : {}) };
  } catch {
    answer = { reached: false };
  }
  postMessage(answer);
}

onmessage = beat;
beat();
setInterval(beat, EVERY_MS);
