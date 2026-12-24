# Knightmare Server

The standalone server for **Knightmare Arcade**: it indexes a retro game
library **you own**, on **your network**, serves the Arcade menu and cover
art to your TV/PC app, and can temp-copy one game at a time to a Fire TV /
Android TV stick (ADB) and launch it in RetroArch.

**Ships with no games, no ROMs, no BIOS files, and no emulator cores.**
You supply the library; emulation is performed by RetroArch (a separate
app, cores downloaded by you in-app). Same model as Plex/Jellyfin: the
player is the product, the content is yours.

## Library layout

Point the server at a folder with one subfolder per system:

```
roms/
  gb/  nes/  snes/  megadrive/  gba/  n64/  psx/  Atari Jaguar/
```

Aliases work too (`genesis`, `ps1`, `jaguar`, `gbc`, ...). The index is
rebuilt on every start and on `POST /api/rescan`. Cover art/screenshots
are matched from [libretro-thumbnails](https://github.com/libretro-thumbnails)
for your titles and cached locally in `art/` (disable with
`"art_fetch": false`); art is never redistributed beyond your network.

## Install — Windows (one click)

Elevated PowerShell, in this folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
# or non-interactive:
powershell -ExecutionPolicy Bypass -File .\install.ps1 -RomRoot "D:\Games\roms" -Port 8790
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Uninstall
```

Installs to `C:\KnightmareArcade\server`, writes `config.json`, opens the
firewall port on Private networks only, registers the `KnightmareServer`
scheduled task (startup, SYSTEM, restart-on-failure), starts it, and
prints the LAN URL to enter in the app. Needs Python 3.10+ (installer
offers a winget install). ADB launch additionally needs Android
platform-tools (`adb.exe`) on PATH or `-Adb <path>`, with ADB debugging
enabled on the stick.

## Install — Docker

```bash
KA_ROMS=/path/to/your/roms docker compose up -d   # http://<host>:8790
```

Library is mounted read-only. Index/art/UI serving works anywhere;
ADB-to-stick launch from a container needs host networking + `adb` in the
image, so for launch support prefer the Windows install (or run
`arcade.py` directly on a LAN machine).

## Run directly (any OS)

```bash
python arcade.py --rom-root /path/to/roms --port 8790
python arcade.py --fetch-art   # refresh art cache once, then exit
python arcade.py --rescan      # rebuild index.json, then exit
```

Stdlib only — no `pip install`. If a `ui/` folder sits beside `arcade.py`
(or `../app/ui` exists), the full Arcade menu is served at `/`; otherwise
`/` is a setup/status page showing the indexed game count.

## Configuration

Priority: CLI flags > environment > `config.json` > defaults.
See `config.example.json`.

| Key | Env | Default | Meaning |
|---|---|---|---|
| `rom_root` | `KA_ROM_ROOT` | `./roms` | your library folder |
| `port` | `KA_PORT` | `8790` | HTTP port |
| `bind` | `KA_BIND` | `0.0.0.0` | listen address |
| `adb` | `KA_ADB` | `adb` | adb executable for stick launch |
| `stick` | `KA_STICK` | *(client IP)* | default stick `host:port`; normally the requesting TV's IP is used, so every TV plays on itself |
| `art_dir` | `KA_ART_DIR` | `./art` | cover-art cache |
| `data_dir` | `KA_DATA_DIR` | script folder | `index.json` / `art.json` / `launch.log` |
| `ui_dir` | `KA_UI_DIR` | auto | Arcade menu folder |
| `art_fetch` | — | `true` | auto-fetch art cache in background |
| `token` | `KA_TOKEN` | *(off)* | if set, launch/rescan calls need `X-KA-Token` |

Legacy env names `ARCADE_NAS` / `ARCADE_STICK` / `ARCADE_ADB` are still read.

## API

| Route | What |
|---|---|
| `GET /` | Arcade menu (or setup/status page) |
| `GET /api/health` | version, game count, per-system counts, rom_root status — used by the app's **Test Connection** |
| `GET /api/index` | `[{system, title, file, size}]` |
| `GET /api/art` | `{"system\|file": {box, snap}}` art map |
| `GET /api/rom?system=&file=` | stream one indexed ROM (native-app cache fill) |
| `POST /api/launch` `{system, file}` | temp-copy to requesting stick + RetroArch intent (`QUITFOCUS` returns to Arcade on exit) |
| `POST /api/rescan` | rebuild the index |
| `POST /api/fetch-art` | refresh the art cache in the background |
| `GET /api/cores` | core-manager catalog (install state lives in the TV app's native bridge; `501` on download/remove here) |
| `POST /api/launch` also accepts `core` | pick a non-default core `.so` from the catalog for that system |

Launch and ROM streaming validate against the index — no arbitrary paths.

## Security notes

- LAN only. **Never port-forward this server to the internet** — it serves
  your library to anyone who can reach it. Set `token` if your LAN is shared.
- The server never modifies your library; the stick copy is a single temp
  file, replaced on each launch.
- RetroArch + cores are installed by you on the stick; core licenses are
  audited in [`../docs/LICENSES.md`](../docs/LICENSES.md).
