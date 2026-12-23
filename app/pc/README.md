# Knightmare Arcade — PC (Windows)
Tauri 2 wrapper around the shared `../ui` web core (same UI as Fire TV).
Build in GitHub Actions (windows-latest + Rust) or locally:
`cargo install tauri-cli --version "^2"` then `cargo tauri build` in this folder.
PC launch path: UI -> user's game server `/api/launch`; native PC emulator
intent/process bridge is a later milestone. No games bundled — BYO library.
