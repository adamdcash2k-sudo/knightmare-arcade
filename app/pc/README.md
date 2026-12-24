# Knightmare Arcade — PC (Windows)

Tauri 2 wrapper around the shared `../ui` web core (same UI as Fire TV).
No games bundled — bring your own library via Knightmare Server
(`../../server/`); first run opens the server setup screen
(address + Test Connection), stored in local storage.

## Build

CI: the `windows` job in `.github/workflows/build.yml` (repo root) builds
MSI + NSIS installers on `windows-latest` and uploads them as the
`knightmare-arcade-windows` artifact. Icons are generated in CI from
`app/ui/art/icon.png` (`cargo tauri icon`), so no binary icons live in git.

Locally (Windows, Rust + MSVC Build Tools + WebView2):

```powershell
cargo install tauri-cli --version "^2" --locked
cd app\pc
cargo tauri icon ..\ui\art\icon.png   # once: generates src-tauri\icons\
cargo tauri build                     # -> src-tauri\target\release\bundle\
```

## Known gaps (see ../../docs/PC-BUILD.md)

- Unsigned installers → SmartScreen warning until a code-signing cert.
- Launch still routes through the server's ADB-to-stick path; a native
  PC emulator bridge (local RetroArch process) is a later milestone.
- No auto-updater, no gamepad-native shell controls beyond the web UI's.
