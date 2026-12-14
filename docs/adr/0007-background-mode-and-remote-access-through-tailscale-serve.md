# Background Mode, and remote access through `tailscale serve` with the server still on localhost

**Status (2026-12-12):** accepted with the Phase 4 spec (#45). The Host check is an Origin allowlist, as below. Confirmed on the real setup (2026-12-14, #53): `tailscale serve` passes the browser's Host through (`<machine>.<tailnet>.ts.net`), and adds an `X-Forwarded-Host` with the same name. The reader doesn't read `X-Forwarded-Host`.

Phase 4 lets me read on my iPad from the Library on my Windows PC. That needs two things ADR 0003 ruled out: a server that keeps running with no reader window open, and requests that don't come from `127.0.0.1` in the address bar.

## Decision

1. **The server stays bound to `127.0.0.1`.** Nothing on the LAN or the internet can reach the port. Remote access goes only through `tailscale serve` on the same PC. Serve takes HTTPS requests from devices on my tailnet, at `https://<machine>.<tailnet>.ts.net`, and proxies them to `http://127.0.0.1:<port>`. Serve, never Funnel: Funnel would put the reader on the public internet.
2. **`allowed_hosts` in `config.toml`.** It is an optional list of extra names the reader answers to, exactly as they appear in the browser's address bar (`<machine>.<tailnet>.ts.net`, plus `:<port>` if Serve uses a port other than 443). It is empty by default, which keeps today's behaviour exactly.
   - **Host check:** a request passes if its Host is `127.0.0.1` or `localhost` at the reader's port, or one of `allowed_hosts`. Anything else gets 400, as today. A page elsewhere that points its own name at `127.0.0.1` (DNS rebinding) still sends its own name, so it's still refused.
   - **Origin check:** a request that changes something and carries an Origin passes only if that Origin is one of the reader's own: `http://127.0.0.1:<port>`, `http://localhost:<port>`, or `https://<entry>` for each entry in `allowed_hosts`. Only `https` is accepted for an allowed host, because Serve only speaks HTTPS. This replaces today's "Origin must equal Host" test. It is at least as strict, and it doesn't depend on whether Serve passes the browser's Host through or rewrites it to `127.0.0.1`.
   - **Remote requests:** a request is *remote* when it came through an allowed host: its Host or its Origin names one. Serve passes the browser's Host through, so the Host alone would do; the Origin costs nothing to check. Being taken for remote only takes something away, so none of these needs trusting further. A remote request can't open the Windows folder picker, which would appear on the PC's screen and not on the iPad. Everything else works as it does locally.
3. **Background Mode.** The server can run with its heartbeat watch switched off, so it keeps running with no reader window open.
   - **Starting:** `python -m reader --background`, through the launcher and its own Start-menu shortcut. If our server is already running in the foreground, the launcher asks it to switch to Background Mode, and doesn't start a second one.
   - **Stopping:** a "Stop" shortcut runs the launcher, which asks the server to stop through the existing shutdown route (the reader's own header is still required). Deploying stops it the same way.
   - `/api/health` says whether the server is in Background Mode. The launcher checks this when the reader window closes, and leaves a Background Mode server running.
   - Outside Background Mode, nothing changes. The heartbeat still stops the server about 60 s after the last UI goes quiet, and the launcher still stops it when its window closes.

## Considered Options

- **Bind to `0.0.0.0` or to the Tailscale interface's address.** Anything that can route to the PC could then reach the reader, with no TLS. A LAN binding is also reachable by every device on the Wi-Fi. It would also make the Host and Origin checks the only line of defence.
- **Tailscale Funnel, or any other public tunnel.** This puts a reader with no accounts on the public internet. Ruled out by the "no cloud hosting or accounts" scope.
- **Accept any Host when Background Mode is on.** This reopens DNS rebinding for every site I visit on the PC.
- **A tray icon to start and stop it.** It needs a native GUI dependency (pystray and Pillow, or pywin32) for something two shortcuts do. It could come later.
- **A Windows service.** Services run in session 0, outside my login. They can't show the folder picker, and they may not see a drive letter mapped in my session. They also need admin rights to install.

## Consequences

- Anyone who can reach the PC through my tailnet can use the reader, with no login. This is acceptable for a one-person tailnet. Sharing the PC's node with anyone else would mean adding Tailscale ACLs. Checking the `Tailscale-User-Login` header Serve adds is a possible later step.
- The PC must be awake for the iPad to reach it. The reader doesn't stop Windows sleeping.
- With the server reachable from two devices at once, the Reader State is shared: the last Reading Position saved wins, and so does the last Reader Tab set saved. See #45. Only moving in a Book saves its Reading Position, and a Book left open on one device moves to the other's newer place when I come back to it: the window shown or focused again, or its Reader Tab made active (#61).
- Tests can't run Tailscale. They send the Host and Origin a Serve request would carry, and the real setup is checked by hand on the deployed app.
