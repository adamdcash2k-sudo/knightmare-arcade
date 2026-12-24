# Core Manager (M1) — JS bridge contract

Settings → CORES in the shared UI (`app/ui/index.html`) lists every core per
system with alternates, status, and Download / Update / Remove, mirroring
RetroArch's Download a Core + Core Updater. No cores are bundled; they are
fetched on demand from the official libretro buildbot, same model as
RetroArch. ★ default per system persists in `localStorage` (`ka_core_<sys>`)
and is sent with `POST /api/launch` as `core` (server whitelist-validates it
against the catalog for that system).

## Catalog (verified 2026-12-23, buildbot nightly, armeabi-v7a + arm64-v8a)

URL pattern: `https://buildbot.libretro.com/nightly/android/latest/<abi>/<file>.zip`

| System | Recommended | Alternates |
|---|---|---|
| SNES | Snes9x `snes9x_libretro_android.so` | bsnes `bsnes_…` |
| NES | FCEUmm `fceumm_…` | Nestopia `nestopia_…`, Mesen `mesen_…` |
| GB | Gambatte `gambatte_…` | SameBoy `sameboy_…` |
| GBA | mGBA `mgba_…` | VBA-M `vbam_…` |
| Genesis | Genesis Plus GX `genesis_plus_gx_…` | PicoDrive `picodrive_…` |
| N64 | Mupen64Plus-Next `mupen64plus_next_gles3_…` | ParaLLEl N64 `parallel_n64_…` |
| PSX | PCSX ReARMed `pcsx_rearmed_…` | Beetle PSX `mednafen_psx_…` (not `beetle_psx` — 404) |
| Jaguar | Virtual Jaguar `virtualjaguar_…` | — |

Catalog is mirrored in three places (keep in sync): UI `CORES`,
`CoreManager.kt` `CoreCatalog`, server `arcade.py` `CORE_CATALOG`.

## Android bridge: `window.KnightmareCores`

Implemented in `CoreManager.kt`, registered in `MainActivity` via
`addJavascriptInterface(..., "KnightmareCores")`. Cores install to
app-private storage: `filesDir/cores/<file>` plus a `<file>.json` sidecar
(`version` = buildbot `Last-Modified` nightly date, `abi`, `url`,
`downloadedAt`). ABI = first of `Build.SUPPORTED_ABIS` in
{arm64-v8a, armeabi-v7a}; other ABIs get a clean error. Downloads run on a
single background executor (one at a time; UI queues Download-Recommended /
Update-All), unzip takes only the expected `.so` entry (zip-slip safe),
install is atomic via `.part` rename.

All methods return JSON strings:

- `listCores()` → `{ok, abi, supportedAbis, dir, busy, cores:[{id, system,
  name, file, installed, size?, modified?, version?, downloadedAt?, abi?}]}`
- `downloadCore(id)` → `{ok:true, started:id}` or `{ok:false, error}`.
  Async progress via `window.__kaCoreEvent(jsonString)` with
  `{id, status:"downloading", progress:0-100}`,
  `{id, status:"installed", progress:100, core:{…status}}`, or
  `{id, status:"error", error}`. Update = `downloadCore` again (nightly).
- `removeCore(id)` → `{ok, removed, core:{…status}}`
- `corePath(id)` → absolute path of installed `.so`, or `""` (for the M2
  native launch bridge).

Security note: the bridge is only safe because the WebView loads the bundled
local UI. If remote UI loading is ever added, gate the interface on origin.

## Browser / server fallback

Without the bridge (desktop browser, server-served UI), the screen still
renders the full catalog and ★ defaults work, but status shows
**STATUS UNKNOWN** and Download/Update/Remove explain the app is required.
Server endpoints (`arcade.py`):

- `GET /api/cores` → catalog with `installed:null, version:null`,
  `bridge:false`, and both buildbot URLs per core. The server deliberately
  does not probe the TVs for install state.
- `POST /api/cores/download|update|remove` → `501` with the bridge-required
  message (no silent fake success).

## Known M2 seam

Cores land in Arcade-private storage, which RetroArch (a different app)
cannot read. Today's server launch still points RetroArch at its own cores
dir (`/data/data/com.retroarch.ra32/cores/`), so a ★ alternate only launches
if that core also exists there. M2 (native launch bridge) must either copy
the chosen core somewhere RetroArch-readable (e.g. `getExternalFilesDir`)
or load cores in-process. The manager itself is complete for M1.
