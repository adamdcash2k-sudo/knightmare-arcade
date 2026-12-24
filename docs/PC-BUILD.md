# Knightmare Arcade — PC (Tauri) Build Verification

Checked Dec 23, 2026 against `app/pc/` scaffold. Verdict: **feasible in
GitHub Actions as-is after the fixes below; first green run still needs
to be observed** (no local Windows/Rust toolchain in this workspace).

## What was already right

- `src-tauri/src/main.rs` + `build.rs`: minimal correct Tauri 2 entry.
- `frontendDist: "../../ui"` resolves to `app/ui` — the shared web core,
  no build step, no `package.json` needed.
- `identifier: com.knightmare.arcade`, MSI + NSIS targets declared.
- No plugins/capabilities needed for a pure webview shell.

## Gaps found and fixed in this pass

| Gap | Fix |
|---|---|
| `bundle.icon: []` and no `src-tauri/icons/` — NSIS/MSI bundling fails or ships iconless | Icon paths declared in `tauri.conf.json`; CI generates them from `app/ui/art/icon.png` (512×512) via `cargo tauri icon`, keeping binaries out of git |
| No Windows CI job (workflow was Android-only) | `windows` job added to root `.github/workflows/build.yml`: `windows-latest` + stable Rust + rust-cache + `cargo tauri build`, uploads MSI/NSIS artifact. Note: the copy under `app/.github/` is inert — GitHub only runs repo-root workflows |
| No WebView2 install strategy | `webviewInstallMode: downloadBootstrapper` (small installer, fetches runtime if absent) |
| Window had no label/min-size/centering | Added (`main`, 960×540 min, centered) |
| No release profile | `panic=abort, lto, opt-level=s, strip` in `Cargo.toml` |
| First run pointed at a hardcoded LAN IP with no test | UI now opens server setup on first run (no saved server) with **Test Connection** against `/api/health` |

## Remaining gaps (not blockers for a first build)

1. **Unsigned installers** — SmartScreen "unknown publisher" until an
   OV/EV code-signing certificate is bought and wired into CI secrets.
   Fine for sideload/direct sale with instructions; not store-ready.
2. **No `Cargo.lock`** — CI resolves latest Tauri 2.x each run; commit a
   lockfile after the first green build for reproducibility.
3. **PC launch bridge missing** — Play still calls the server's
   `/api/launch`, which ADB-launches on a TV stick. Playing *on the PC*
   needs a native bridge: download ROM from `/api/rom` to cache, spawn
   local RetroArch with the right core, return focus on exit. That's
   the real PC-parity milestone (STANDALONE-PLAN M5).
4. **CSP is `null`** — acceptable while the UI only talks to the user's
   LAN server; tighten before store submission.
5. **No auto-updater** — Tauri updater plugin + signing keys later.
6. **Gamepad** — relies on the web UI's keyboard/D-pad handling;
   Gamepad API mapping in the UI is the cheap path, native later.
7. **CI cost/time** — `cargo install tauri-cli` compiles from source
   (several minutes; rust-cache helps the app build, not the CLI).
   `tauri-apps/tauri-action` is the alternative if this gets slow.

## Feasibility notes

- `windows-latest` runners include MSVC Build Tools + WebView2, which
  is everything Tauri 2 needs — no extra setup steps.
- The same job shape extends to macOS/Linux later (`macos-latest`,
  `ubuntu-latest` + webkit2gtk deps) if Adam wants those builds.
- Embedded-core PC parity inherits the license rules in
  `docs/LICENSES.md` — same sellable set, native `.dll` cores.
