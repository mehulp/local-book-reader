# PROTOTYPE: Book Mode page curl and sound (throwaway)

**Question:** which curl looks right, and does sound timed to it still feel good after a couple of hundred turns?

It is not part of the app: no Library, no Reader State, nothing saved.

```bash
.venv/bin/python prototype/book-mode/run.py     # then open http://127.0.0.1:5178/
```

It needs PDF.js (`scripts/fetch_pdfjs.py`). The first run downloads StPageFlip 2.0.7 into `vendor/` and writes two sample PDFs into `samples/`.

**Turn pages:** click or tap (the left part goes back), drag or flick, arrow keys, Space, Page Up/Down, Home, End. Hold a key to skip without animation. `H` hides the controls.

**Compare:** A is our own WebGL curl, B is StPageFlip (also `?variant=curl` / `?variant=stpageflip`).

**iPad:** `tailscale serve --bg --https=8443 5178` on the PC, then open `https://<pc>.<tailnet>.ts.net:8443/`. Turn it off with `tailscale serve --https=8443 off`.

## Recording real page sounds

The synthesised sound is a placeholder. Record a real book with a phone in a quiet room, close to the page, then put clips in `sounds/`, or in a folder inside it to make a set of its own (`.wav`, `.mp3`, `.m4a`):

- `turn-1.wav`, `turn-2.wav`, …: one whole turn each, trimmed to start as the paper moves, about half a second; or
- `lift-*.wav`, `swish-*.wav`, `land-*.wav`: the three parts.

Reload and pick the set in the toolbar. Six to eight takes are enough.

## To judge

- Curl shape, shadows and speed, after about 200 turns.
- One page against two.
- "worst frame" (A only) and "page drawn in" in the corner, on the PC and the iPad.
- On the iPad: is there sound with the silent switch on? Does Safari's edge swipe get in the way?
- A converted EPUB and a real scan, through "Open a PDF…" (use copies).

## Verdict

- **Sound (2026-12-26):** `paperback`, one clip: BigSoundBank "Pages that turn #8" by Joseph SARDIN (CC0), https://bigsoundbank.com/pages-that-turn-8-s2215.html. `sounds/` is git-ignored, so the file has to be copied into the app when Book Mode is built.
- **Animation (2026-12-26):** A, our own WebGL curl.
- **Dictionary (2026-12-26):** in Book Mode, only the typed Dictionary box. No word or text selection on the page, so clicking and dragging anywhere still turns.
