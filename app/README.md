# ◈ Knightmare Arcade
A gothic, holographic front-end for **your own** retro game library, on your
own network. Rotating hologram consoles → floating cover art + screenshots →
click and play. One codebase: Fire TV, Android TV, and Windows PC.

## Bring your own games (legal positioning)
Knightmare Arcade ships with **no games, no ROMs, and no emulator cores**.
It is a menu/launcher. You point it at a server on your network that indexes
a library you already own; games stream/temp-copy from *your* storage to
*your* device. Emulation is performed by RetroArch (separate app, cores
downloaded by you in-app). This is the same model as Plex/Jellyfin for media:
the player is sellable, the content is the user's.

- Never bundle, host, link to, or facilitate downloading copyrighted ROMs.
- Cover art/screenshots: fetched from libretro-thumbnails for the user's own
  titles and cached locally; commercial release needs an art-source review
  (user-supplied art / ScreenScraper API terms / placeholder-first mode).
- Console names used nominatively to identify systems; artwork is stylized,
  no manufacturer logos. Trademark review before commercial launch.
- RetroArch/libretro: no code copied or linked in this shell, so no GPL
  obligation attaches to this codebase. If cores are ever embedded, each
  core's license (GPL/LGPL/MIT etc.) applies per core — audit before shipping.
- BIOS files (e.g. PSX) are user-supplied, never bundled.

## Architecture (Route B)
- `ui/` — shared web core (concept 1 hologram carousel + concept 2 floating
  covers), keyboard/D-pad/mouse nav, configurable server URL (⚙ Server),
  Knightmare Picks + search. Talks to a game server API:
  `GET /api/index`, `GET /api/art`, `POST /api/launch`.
- `android/` — Kotlin WebView wrapper, leanback launcher, Fire TV sideload APK.
  Built by GitHub Actions (`.github/workflows/build.yml`), no local SDK needed.
- `pc/` — Tauri 2 Windows wrapper around the same `ui/`.
- Server (existing, `../arcade.py`): indexes the user's NAS/share, serves
  art, temp-copies one ROM and launches RetroArch. Productizing = a small
  installable server app any user can run against their own share.

## Sellable roadmap
1. Shell MVP on bedroom Fire TV + PC (this scaffold).
2. Native RetroArch intent bridge in Android wrapper (drop ADB dependency);
   PC emulator bridge.
3. User server installer (Windows service / Docker) + first-run setup wizard:
   pick share → index → art fetch.
4. Save/state sync across devices via server.
5. Embedded libretro cores option (license-audited) for single-app install.
6. Store readiness: signing, privacy policy (no telemetry by default),
   Amazon Appstore / direct-sale licensing, trademark + art review.

## Build
Push to GitHub → Actions builds debug APK artifact. Sideload:
`adb connect <stick>:5555 && adb install app-debug.apk`.
