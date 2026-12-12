# The app is a localhost Python server shown in an Edge `--app` window

**Status (2026-12-12):** still binding, with two changes proposed in ADR 0007 for Phase 4 (#45). The server stays bound to localhost, and the Edge window stays the way the reader is opened on Windows. But a **Background Mode** turns the heartbeat shutdown off, so the server keeps running with no window. An optional `allowed_hosts` list also lets requests proxied by `tailscale serve` in. The lifecycle below is unchanged outside Background Mode.

The backend is FastAPI on native Windows Python, on a **fixed** localhost port. The UI is Edge launched with `--app=<url> --user-data-dir=%LOCALAPPDATA%\LocalBookReader\edge-profile --no-first-run --no-default-browser-check`. Edge is chosen over Chrome because it is always installed on Windows.

The dedicated profile is the important part. Without it, `msedge --app` hands the window to any Edge process already running and exits at once, so the launcher can't tell when the window closes. The profile lives on C:, not on the library drive, to keep browser cache out of the backed-up Library.

Lifecycle:
- **Single instance**: the launcher probes `/api/health` on the fixed port, which names the app and its version. If it's our server, the launcher only brings the existing window forward. If it's something else, the launcher fails with a clear message instead of picking a random port.
- **Shutdown**: the launcher waits on the Edge process. The server also exits after about 60 s with no heartbeat from the UI, to cover crashes and killed processes.

## Considered Options

- **Electron / Tauri**: these bring a Node or Rust toolchain into a project whose scanning and storage are Python anyway.
- **pywebview (WebView2)**: the window would be the process, which removes the profile and heartbeat workarounds. Rejected for its native dependency (pythonnet) and its weaker DevTools.
