# Local Book Reader

An offline Windows reader for a personal Library of PDF books on disk. It remembers where you left off in every Book and which Books were open. It keeps that Reader State beside the Library, so a backup of the Library includes it.

The reader is **PDF-only**, on purpose. EPUB support was planned for Phase 3, but it was dropped for good on 2026-12-11. EPUBs are converted to PDF outside the reader. The vocabulary is in [`GLOSSARY.md`](GLOSSARY.md), the decisions are in [`docs/adr/`](docs/adr/), and how to develop, test and deploy is in [`CLAUDE.md`](CLAUDE.md).

## Book Mode

The **Book Mode** button in a Reader Tab shows the Book one or two pages at a time, filling the window, with pages that curl and a paper sound as they turn. **Document Mode** is the reader as it otherwise is. Switching keeps your place.

- **Turning:** click or tap a page, drag it, or flick it. The arrow keys, Page Up, Page Down, Space, Home and End work too.
- **Controls:** they fade after a few seconds. Move the mouse to bring them back, or tap near the top edge on an iPad.
- **Choices:** the page sound on or off; one page, two, or whichever suits the window (Auto); full screen.
- **Bookmarks and the Dictionary** work as in Document Mode. With two pages showing, "Bookmark this page" takes the left one unless you choose the right.
- **Not in Book Mode:** selecting or quoting text, looking up a word on the page, links, find and zoom. Use Document Mode for those (ADR 0009).

## Reading on an iPad

You can open the reader from an iPad, or any other device on your own Tailscale network, through `tailscale serve` on the PC. The reader itself still listens only on `127.0.0.1`. Serve, running on the same PC, is the only thing that talks to it (ADR 0007).

1. Once, in the Tailscale admin console's DNS settings, turn on **MagicDNS** and **HTTPS Certificates**.
2. On the PC, in PowerShell, serve the reader's port to your tailnet:

   ```powershell
   tailscale serve --bg 47231
   ```

   It prints the address the iPad will use, such as `https://pc.tailnet.ts.net/`. It keeps serving, across restarts, until you reset it. 47231 is the reader's port; if you set another `port` in `config.toml`, serve that one instead.
3. Add that name to `allowed_hosts` in `%LOCALAPPDATA%\LocalBookReader\config.toml`, without `https://` or the slash:

   ```toml
   allowed_hosts = ["pc.tailnet.ts.net"]
   ```

4. Start the reader in **Background Mode**, so it keeps running with no window open. If it's running already, run **Stop Local Book Reader** from the Start menu first, so it reads the new setting. Then run **Local Book Reader (background)**. To have it start this way every time you log in, deploy with `--start-at-logon`.
5. On the iPad, install the Tailscale app and sign in to the same tailnet. Then open the address in Safari. If you like, use Share, then **Add to Home Screen**, to open it like an app.

To see what's being served, or to stop serving:

```powershell
tailscale serve status
tailscale serve reset
```

- **Never use `tailscale funnel`.** Funnel puts what it serves on the public internet, and the reader has no login.
- **The PC must be awake.** The reader doesn't stop Windows sleeping, and a sleeping PC can't be reached.
- **Anyone on your tailnet can use the reader.** That's fine for a tailnet of your own devices. Don't share the PC with other people's tailnets without Tailscale ACLs.
- **The folder picker is the PC's alone.** In Settings it would open on the PC's screen, so the iPad doesn't offer it; paste the Library folder's path there instead. Everything else works the same on both.

## Roadmap

| Phase | Theme | Status |
| ----- | ----- | ------ |
| 1 | The offline PDF reader: Shelf, Covers, Reader Tabs, exact Reading Positions, Continue Reading, the Windows launcher and deploy (#1) | Done |
| 2 | Library management: Book counts, list view, choosing the Library Root in Settings, deleting Books and setting aside duplicates by moving them, never deleting them (ADR 0006) | Done |
| 3 | Reading features: Reading Status (Not started / Reading / Finished), per-page Bookmarks and Notes (#34) | Done |
| 4 | iPad and remote access, the dictionary and quotes: a background server mode, the reader reached from an iPad through `tailscale serve` (the server stays on localhost), an offline dictionary with synonyms, and selected text quoted into a new Bookmark's Note (#45) | Done |
| 5 | Comic/animation pipeline: a separate tool, plus the reader's metadata export hook (Notes included) if that tool turns out to need one | Later |

Phases 4 and 5 swapped places on 2026-12-12, so the reader is complete end to end before the separate comic tool starts.

Out for good: EPUB or any other format besides PDF; cloud hosting or accounts of the reader's own (Tailscale is the user's own private network, not a service the reader depends on); PDF editing; OCR.

## Credits

The page-turn sound (`reader/web/sounds/page-turn.wav`) is ["Pages that turn #8"](https://bigsoundbank.com/pages-that-turn-8-s2215.html) by Joseph SARDIN, BigSoundBank.com, under CC0.
