# Knightmare Arcade — Native App Architecture Plan
Dec 23, 2026 · Decision-ready · No repo created yet (Adam approval first)

## Vision (Adam, Dec 23, 2026)
Sideloadable Fire TV application, Knightmare-styled: holographic rotating game
systems → click system → cover art + screenshots floating in menu → click game
→ play. Systems/games/art pulled from network (Azathoth NAS
`\\192.168.1.3\Entrance\Games\Retropie\roms`, 5,076 games indexed). Bedroom TV
first, den + downstairs later, Xbox explored later. Stick storage must not fill.

## Current state (proven)
- RetroArch ra32 (1.22.2) on bedroom stick 192.168.1.140, cores downloaded
  in-app (Snes9x verified, others grabbed Dec 23), Super Castlevania IV boots.
- Knightmare Arcade web launcher live http://192.168.1.2:8790 (Leviathan):
  index.json (5,076), art.json + 171 MB cached boxart/snaps (7,423 images),
  rotating console carousel UI, `/api/launch` temp-copies one ROM NAS→stick
  `/sdcard/ROMs/temp/` via ADB and intent-launches RetroArch with explicit
  core path. Verified end-to-end.
- Leviathan build tooling checked Dec 23: adb, Python 3.11, Node present.
  **No Java, Gradle, Android SDK/NDK, git, cmake, or Godot on PATH.** Any
  native route starts with a toolchain install (JDK 17 + Android cmdline
  tools + SDK/NDK, ~3–6 GB) or builds in GitHub Actions.

## Route A — True RetroArch fork ("rebuild RetroArch on GitHub")
Fork libretro/RetroArch, rebrand, add custom holographic menu driver in C,
network content browsing, ship own APK.

- **License:** GPLv3. Fork is legal; distributing APK obliges publishing
  complete corresponding source under GPLv3, keeping notices, no added
  restrictions. Cores each carry own licenses (mostly GPL/LGPL/MIT) — bundling
  cores adds per-core source obligations; downloading cores at runtime from
  libretro buildbot avoids most of it. Trademark: cannot imply libretro
  endorsement; rebrand fully (name, icons, package id e.g.
  `com.knightmare.arcade`).
- **Build:** Android port builds with NDK + Gradle wrapper in
  `pkg/android/phoenix` (flavors: ra32/aarch64/play). Bedroom stick is
  32-bit only (armeabi-v7a) → ra32 flavor mandatory. Full build is large
  (C codebase ~1M+ lines with deps), first build 30–90 min on Leviathan,
  incremental menu-driver work in C against gfx_display/menu APIs.
- **Menu driver:** new driver beside xmb/ozone/rgui/glui in `menu/drivers/`.
  Holographic rotating consoles = textured quads in the menu gfx pipeline
  (OpenGL ES), layered art + scanline/glow shaders; true 3D console models
  possible but asset-heavy. Floating cover/screenshot = thumbnail textures
  with parallax — doable, all custom C.
- **Network content:** this build has no SMB client in settings (verified on
  stick). Fork would add SMB/HTTP content source or reuse :8790 service:
  playlist entries pointing at temp-copied ROMs, or VFS HTTP streaming.
  Significant C work either way.
- **Cores/saves:** native core management, save states, shaders, netplay —
  all inherited free. Saves in app-private dirs; sync to NAS = custom code.
- **APK size:** ~175 MB (ra32 1.22.2 measured) before assets.
- **Effort:** toolchain + first green build 1–2 sessions; rebrand 1; custom
  menu driver MVP 4–8 sessions; network library 3–6; polish/QA ongoing.
  Every upstream RetroArch update = merge conflict surface forever.
- **Risk:** highest. C menu-driver bugs = black screens on TV; input bugs
  already observed in stock build (Virtual device fallback). Solo maintenance
  of a giant fork.

## Route B — Knightmare Arcade native app (frontend shell) ★ RECOMMENDED
Own Android/Fire TV app (Kotlin + Jetpack Compose for TV, or Godot) that IS
the holographic menu; games launch into installed RetroArch via documented
intent extras (`ROM`, `LIBRETRO` full core path, `QUITFOCUS`) — the exact
mechanism already verified from the web launcher, minus ADB.

- **License:** our code, our license (proprietary or MIT, Adam's call).
  No GPL obligation because no RetroArch code is linked/copied; cores stay
  RetroArch's, downloaded in-app as today. Later optional phase: embed
  libretro cores directly via libretro API (API itself is permissive; each
  core's license then applies per core).
- **Build:** standard Android Gradle project, JDK 17 + SDK only (no NDK for
  Kotlin/Compose). GitHub Actions can build APKs free, so Leviathan toolchain
  is optional. Godot alternative: Adam already has Descent in Godot 4 +
  MetSys; Godot export to Android needs SDK+JDK too, and TV focus navigation
  is manual. Kotlin/Compose TV has focus handling built for remotes.
- **Holographic rotating consoles:** Compose Canvas / OpenGL ES layered art:
  console artwork (already have SVG set in `consoles/`), rotation carousel
  with perspective, glow/scanline shaders, particle dust. True 3D models
  later via Filament/SceneView if wanted — asset pipeline is the cost, not
  code. Floating cover/screenshot: art from :8790 service, parallax float
  animation on focus — native Compose animation, hours not weeks.
- **Network:** extend existing :8790 API — `/api/index`, `/api/art`,
  add `/api/rom?system=&file=` (stream ROM to app cache on stick, one game
  at a time, delete previous), `/api/version` for updates. App caches index
  + art thumbnails locally (bounded, e.g. 300 MB LRU), ROMs never accumulate.
  Server stays on Leviathan (NAS access proven); later CashSurface.
- **Input:** Fire remote D-pad + Xbox controller via Compose TV focus +
  key events; gamepad in-game is RetroArch's job (already paired).
- **Saves/states:** RetroArch app-private as today. Phase 2: Arcade service
  syncs `/sdcard/RetroArch/saves|states` ↔ NAS per game on launch/exit, so
  bedroom/den/downstairs share saves. (Stock RetroArch cloud sync is
  WebDAV-based; our service can speak simple HTTP instead.)
- **APK size:** ~10–25 MB shell. Sideload via ADB/Downloader; update check
  against :8790 `/api/version`, self-update prompt (install permission once).
- **Effort:** toolchain/Actions 1 session; shell + carousel MVP 2–3;
  art grid + floating detail 2; launch + cache 1; polish 1–2. Den/downstairs
  = same APK + cores download per stick.
- **Risk:** low-medium. Depends on RetroArch remaining installed per stick
  (acceptable; it's the engine). Intent core-path black-screen failure mode
  known — mitigate by checking core list service-side and clear error UI.

## Comparison
| | A: RetroArch fork | B: Native shell ★ |
|---|---|---|
| Time to holographic menu on TV | weeks of C work | days |
| License | GPLv3, publish source | ours |
| APK | ~175 MB+ | ~10–25 MB |
| Maintenance | merge upstream forever | small codebase |
| Saves/shaders/netplay | inherited | RetroArch's, via intent |
| Xbox later | RetroArch exists on Xbox (dev/retail routes) | shell would need UWP port; engine same |
| "Rebuild RetroArch" purity | literal | Arcade is the face, RetroArch the engine |

## Recommendation
**Route B now, Route A never unless B hits a wall.** Adam's vision is the
menu experience — holographic systems, floating art, click-play — which is
frontend work. Route B delivers it fastest, keeps GPL/merge burden zero, and
reuses everything proven Dec 23 (index, art cache, launch intent). If a
single-app future is wanted, Phase 4 embeds libretro cores in the shell,
arriving at "our own RetroArch" without forking 1M lines of C.

## GitHub structure (after Adam approval; Adam creates repo — Muse GitHub
App cannot create repos, verified Dec 21)
- Repo: `adamdcash2k-sudo/knightmare-arcade` (private recommended; art cache
  and index stay out of git — served by Leviathan, `.gitignore`d)
- `app/` Kotlin/Compose TV app · `server/` arcade.py service ·
  `docs/` this plan · `.github/workflows/build.yml` APK on tag ·
  `consoles/` artwork sources
- Signing keystore generated once, stored by Adam (never in repo/chat);
  same key signs every update or sticks refuse upgrade.

## Phased milestones
0. Adam approves route + creates repo; toolchain (Actions-first) — 1 session
1. Shell MVP: carousel, system click, art grid from :8790 — 2–3 sessions
2. Launch: ROM stream-to-cache, RetroArch intent, error UI — 1 session
3. Floating cover/screenshot detail, search, Picks, polish — 2 sessions
4. Den + downstairs rollout, save sync via service — 1–2 sessions
5. Later: embedded cores / Xbox exploration — scoped separately

## Risks & open questions
- Fire OS scoped storage: ROM cache in app-private dir, RetroArch must read
  it → use shared `/sdcard/ROMs/temp/` as today (proven) or FileProvider URI
  (RetroArch expects path; shared dir simpler).
- PSX BIOS + large ROMs (27.5 GB library): stream time on Wi-Fi; show
  progress; BIOS supplied by Adam into RetroArch system dir.
- Art match gaps (~25% titles): gothic placeholder already designed.
- Signing key loss = reinstall on every stick; back it up with Adam.
- Trademark: console names/art used nominatively to identify systems;
  keep stylized art, no manufacturer logos.
