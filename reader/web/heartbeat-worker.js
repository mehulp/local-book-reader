// Tells the server the UI is still here, about every 15 s; it stops after a minute of
// silence. A worker, because a window hidden for a while has its own timers slowed to
// once a minute, which would cut it too fine.

const EVERY_MS = 15000;

function beat() {
  fetch("/api/heartbeat", { method: "POST" }).catch(() => {}); // the next one may get through
}

beat();
setInterval(beat, EVERY_MS);
