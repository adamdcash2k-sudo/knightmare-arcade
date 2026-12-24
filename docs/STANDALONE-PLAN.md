# Knightmare Arcade — Standalone Phase (Adam directive Dec 23, 2026)

Goal: one application. No visible RetroArch. Exit game → Knightmare Arcade menu.

## Interim (done Dec 23)
- Server launch adds `--es QUITFOCUS com.knightmare.arcade/com.knightmare.arcade.MainActivity`
  so RetroArch quit returns focus to Arcade.
- Next interim hardening: bundled `knightmare.cfg` with `quit_on_close_content="true"`,
  tested against Adam's settings before replacing his cfg (his cfg is in app-private
  storage, unreadable via ADB — do not clobber blind).

## Standalone architecture
Embed libretro cores in the Arcade APK; in-app game Activity (GLSurfaceView +
JNI frontend, Lemuroid-style). Cores ship as `.so` in `jniLibs/armeabi-v7a`
(Fire Stick is 32-bit) and load from the app's native lib dir — no sdcard exec issue.

### Frontend pieces to build
1. JNI bridge: `retro_init/load_game/run/serialize/unserialize`, video refresh
   callback → GL texture, audio callback → AudioTrack, input poll → gamepad/remote.
2. GameActivity: fullscreen GL, controller mapping (Xbox pad + Fire remote),
   pause overlay (Resume / Save State / Load State / Exit to Arcade).
3. Save states + SRAM in app-private storage, keyed system+game; server sync later.
4. ROM delivery unchanged: server streams/copies one ROM to app cache (BYO network).
5. Core options per system (sane defaults, no menu exposure initially).

### Cores + licenses (verify each before commercial release)
| System | Core | License (check) |
|---|---|---|
| SNES | Snes9x | Snes9x license (non-commercial clauses — REVIEW, may need bsnes/higan or permission) |
| NES | FCEUmm | GPLv2 |
| GB/GBC | Gambatte | GPLv2 |
| GBA | mGBA | MPL-2.0 |
| Genesis | Genesis Plus GX | Non-commercial — PicoDrive is ALSO non-commercial; sellable swap is BlastEm (GPLv3). See docs/LICENSES.md |
| N64 | Mupen64Plus-Next | GPLv3 |
| PSX | PCSX ReARMed | GPLv2 |
| Jaguar | Virtual Jaguar | GPLv3 |

GPL cores: shipping binaries obliges source offer for those components; keep
Arcade UI proprietary, cores as separate loadable modules with license notices.
Non-commercial cores are the sellable-product risk — swap or license before sale.

### Milestones
1. SNES prototype in-app (Snes9x .so from buildbot, JNI frontend, Castlevania IV playable, exit to menu).
2. NES/GB/GBA/Genesis cores + input mapping + save states.
3. N64/PSX/Jaguar (GL context, BIOS handling PSX).
4. Remove RetroArch dependency; Arcade-only install on den/downstairs.
5. PC parity (Tauri + same cores native) later.

### N64 black-screen finding (Dec 23)
SNES launches fine; 007 black with gles3, gles2, ParaLLEl names and no-cfg.
No Mupen config dir on stick → core likely never downloaded in RetroArch
(private cores dir unreadable via ADB). Fix interim: Adam downloads
"Mupen64Plus-Next" in RetroArch Online Updater once, or standalone phase
bundles the core and removes this failure mode entirely.

### M2 SNES prototype (Dec 23–24, 2026)
Embedded in-app SNES playback implemented: JNI libretro frontend
(`app/android/app/src/main/cpp/frontend.cpp`, dlopen core), GameActivity
(GLSurfaceView texture + AudioTrack + gamepad/remote mapping + pause overlay
Resume/Save/Load/Exit), save states + SRAM in app-private storage
(`files/states|saves/snes/`), UI launch for SNES via `KnightmareNative`
bridge downloading the ROM from server `GET /api/rom` into app cache
(unzipping library .zips). Core resolution: core-manager download
(`files/cores/`) first, bundled `jniLibs/armeabi-v7a` Snes9x .so fallback;
CI fetches the .so from the libretro buildbot at build time (not committed).
LICENSE FLAG: Snes9x carries non-commercial clauses — prototype/personal use
only until reviewed; swap to bsnes (GPLv3) or license before any sale.
