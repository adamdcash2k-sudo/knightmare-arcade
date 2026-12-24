#!/usr/bin/env python3
"""
Knightmare Server - standalone game-library server for Knightmare Arcade.

Bring your own games: this server indexes a ROM library YOU own, on YOUR
network, serves the Arcade UI + cover art, and (optionally) temp-copies one
ROM to a Fire TV / Android TV stick over ADB and launches RetroArch there.
It ships with no games, no ROMs, no BIOS files and no emulator cores.

Stdlib only - Python 3.10+. Configuration, in priority order:
  1. CLI flags            (--rom-root, --port, ...)
  2. Environment          (KA_ROM_ROOT, KA_PORT, KA_BIND, KA_ADB, KA_STICK,
                           KA_ART_DIR, KA_UI_DIR, KA_TOKEN; legacy
                           ARCADE_NAS / ARCADE_STICK / ARCADE_ADB also read)
  3. config.json beside this file (see config.example.json)
  4. Defaults             (rom_root=./roms, port=8790, bind=0.0.0.0)

Run:  python arcade.py [--config config.json] [--fetch-art] [--rescan]
"""
import argparse
import concurrent.futures
import datetime
import hashlib
import json
import mimetypes
import os
import re
import subprocess
import sys
import threading
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "1.0.0"
BASE = os.path.dirname(os.path.abspath(__file__))

# system id -> (folder aliases under rom_root, libretro-thumbnails repo,
#               RetroArch core display name, core .so on the stick)
SYSTEMS = {
    "gb":           (["gb", "gbc", "gameboy"], "Nintendo_-_Game_Boy",
                     "Gambatte", "gambatte_libretro_android.so"),
    "nes":          (["nes", "famicom"], "Nintendo_-_Nintendo_Entertainment_System",
                     "FCEUmm", "fceumm_libretro_android.so"),
    "snes":         (["snes", "sfc", "superfamicom"],
                     "Nintendo_-_Super_Nintendo_Entertainment_System",
                     "Snes9x - Current", "snes9x_libretro_android.so"),
    "megadrive":    (["megadrive", "genesis", "md", "sega32x"],
                     "Sega_-_Mega_Drive_-_Genesis",
                     "Genesis Plus GX", "genesis_plus_gx_libretro_android.so"),
    "gba":          (["gba"], "Nintendo_-_Game_Boy_Advance",
                     "mGBA", "mgba_libretro_android.so"),
    "n64":          (["n64", "nintendo64"], "Nintendo_-_Nintendo_64",
                     "Mupen64Plus-Next", "mupen64plus_next_gles3_libretro_android.so"),
    "psx":          (["psx", "ps1", "playstation"], "Sony_-_PlayStation",
                     "PCSX ReARMed", "pcsx_rearmed_libretro_android.so"),
    "Atari Jaguar": (["Atari Jaguar", "jaguar", "atarijaguar"], "Atari_-_Jaguar",
                     "Virtual Jaguar", "virtualjaguar_libretro_android.so"),
}
ROM_EXTS = {".zip", ".7z", ".nes", ".smc", ".sfc", ".gb", ".gbc", ".gba",
            ".md", ".gen", ".smd", ".bin", ".z64", ".n64", ".v64", ".iso",
            ".cue", ".chd", ".pbp", ".jag", ".rom", ".32x", ".sms", ".gg"}
CORE_DIR = "/data/data/com.retroarch.ra32/cores/"
RETROARCH_ACTIVITY = ("com.retroarch.ra32/"
                      "com.retroarch.browser.retroactivity.RetroActivityFuture")
ARCADE_ACTIVITY = "com.knightmare.arcade/com.knightmare.arcade.MainActivity"

# M1 core manager catalog — mirrors app/ui CORES and CoreManager.kt.
# Filenames verified 2026-12-23 on buildbot.libretro.com nightly android
# latest (armeabi-v7a + arm64-v8a). Beetle PSX ships as mednafen_psx.
CORE_CATALOG = [
 {"system":"snes","id":"snes9x","name":"Snes9x","file":"snes9x_libretro_android.so","recommended":True},
 {"system":"snes","id":"bsnes","name":"bsnes","file":"bsnes_libretro_android.so","recommended":False},
 {"system":"nes","id":"fceumm","name":"FCEUmm","file":"fceumm_libretro_android.so","recommended":True},
 {"system":"nes","id":"nestopia","name":"Nestopia","file":"nestopia_libretro_android.so","recommended":False},
 {"system":"nes","id":"mesen","name":"Mesen","file":"mesen_libretro_android.so","recommended":False},
 {"system":"gb","id":"gambatte","name":"Gambatte","file":"gambatte_libretro_android.so","recommended":True},
 {"system":"gb","id":"sameboy","name":"SameBoy","file":"sameboy_libretro_android.so","recommended":False},
 {"system":"gba","id":"mgba","name":"mGBA","file":"mgba_libretro_android.so","recommended":True},
 {"system":"gba","id":"vbam","name":"VBA-M","file":"vbam_libretro_android.so","recommended":False},
 {"system":"megadrive","id":"genesis_plus_gx","name":"Genesis Plus GX","file":"genesis_plus_gx_libretro_android.so","recommended":True},
 {"system":"megadrive","id":"picodrive","name":"PicoDrive","file":"picodrive_libretro_android.so","recommended":False},
 {"system":"n64","id":"mupen64plus_next_gles3","name":"Mupen64Plus-Next","file":"mupen64plus_next_gles3_libretro_android.so","recommended":True},
 {"system":"n64","id":"parallel_n64","name":"ParaLLEl N64","file":"parallel_n64_libretro_android.so","recommended":False},
 {"system":"psx","id":"pcsx_rearmed","name":"PCSX ReARMed","file":"pcsx_rearmed_libretro_android.so","recommended":True},
 {"system":"psx","id":"mednafen_psx","name":"Beetle PSX","file":"mednafen_psx_libretro_android.so","recommended":False},
 {"system":"Atari Jaguar","id":"virtualjaguar","name":"Virtual Jaguar","file":"virtualjaguar_libretro_android.so","recommended":True},
]
BUILDBOT = "https://buildbot.libretro.com/nightly/android/latest/{abi}/{file}.zip"
def cores_payload():
    # Server cannot see inside the TV app's private storage (and must not
    # poke the TVs), so install state is honestly unknown here; the
    # Android bridge (window.KnightmareCores) is the source of truth.
    return {"ok":True,"source":"server","bridge":False,
            "note":"Install state unknown in browser mode; manage cores in the Arcade app on the TV.",
            "buildbot":BUILDBOT,
            "cores":[dict(c,installed=None,version=None,
                          url_v7=BUILDBOT.format(abi="armeabi-v7a",file=c["file"]),
                          url_arm64=BUILDBOT.format(abi="arm64-v8a",file=c["file"]))
                     for c in CORE_CATALOG]}


# ---------------------------------------------------------------- config
def load_config(cli):
    cfg = {"rom_root": os.path.join(BASE, "roms"), "port": 8790,
           "bind": "0.0.0.0", "adb": "adb", "stick": "",
           "art_dir": os.path.join(BASE, "art"), "ui_dir": "",
           "art_fetch": True, "token": "", "data_dir": BASE}
    path = cli.config or os.path.join(BASE, "config.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            cfg.update(json.load(f))
    env = {"rom_root": os.environ.get("KA_ROM_ROOT") or os.environ.get("ARCADE_NAS"),
           "port": os.environ.get("KA_PORT"), "bind": os.environ.get("KA_BIND"),
           "adb": os.environ.get("KA_ADB") or os.environ.get("ARCADE_ADB"),
           "stick": os.environ.get("KA_STICK") or os.environ.get("ARCADE_STICK"),
           "art_dir": os.environ.get("KA_ART_DIR"),
           "data_dir": os.environ.get("KA_DATA_DIR"),
           "ui_dir": os.environ.get("KA_UI_DIR"),
           "token": os.environ.get("KA_TOKEN")}
    cfg.update({k: v for k, v in env.items() if v})
    for key in ("rom_root", "port", "bind", "adb", "stick", "art_dir", "ui_dir"):
        val = getattr(cli, key, None)
        if val:
            cfg[key] = val
    if cli.no_art_fetch:
        cfg["art_fetch"] = False
    cfg["port"] = int(cfg["port"])
    for key in ("rom_root", "art_dir", "data_dir"):
        p = os.path.expandvars(os.path.expanduser(str(cfg[key])))
        cfg[key] = p if os.path.isabs(p) else os.path.abspath(os.path.join(BASE, p))
    if not cfg["ui_dir"]:
        for cand in (os.path.join(BASE, "ui"),
                     os.path.join(BASE, "..", "app", "ui")):
            if os.path.isfile(os.path.join(cand, "index.html")):
                cfg["ui_dir"] = os.path.abspath(cand)
                break
    return cfg


def log(cfg, msg):
    line = datetime.datetime.now().isoformat(timespec="seconds") + " " + msg
    print(line, flush=True)
    try:
        with open(os.path.join(cfg["data_dir"], "launch.log"), "a",
                  encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


# ---------------------------------------------------------------- index
def clean_title(filename):
    stem = os.path.splitext(filename)[0]
    stem = re.sub(r"\s*[\(\[].*?[\)\]]", "", stem).strip()
    return stem or filename


def scan_library(cfg):
    """Index rom_root/<system-folder>/*.rom -> [{system,title,file,size,folder}]."""
    games, root = [], cfg["rom_root"]
    if not os.path.isdir(root):
        return games
    by_alias = {a.lower(): sid for sid, (aliases, *_)
                in SYSTEMS.items() for a in aliases}
    for folder in sorted(os.listdir(root)):
        sid = by_alias.get(folder.lower())
        fdir = os.path.join(root, folder)
        if not sid or not os.path.isdir(fdir):
            continue
        for name in sorted(os.listdir(fdir)):
            path = os.path.join(fdir, name)
            if os.path.isfile(path) and os.path.splitext(name)[1].lower() in ROM_EXTS:
                games.append({"system": sid, "title": clean_title(name),
                              "file": name, "folder": folder,
                              "size": os.path.getsize(path)})
    return games


class Library:
    """Thread-safe in-memory index + art map, persisted as JSON in data_dir."""

    def __init__(self, cfg):
        self.cfg, self.lock = cfg, threading.Lock()
        self.games, self.art = [], {}
        self.index_path = os.path.join(cfg["data_dir"], "index.json")
        self.art_path = os.path.join(cfg["data_dir"], "art.json")
        self.rescan()
        if os.path.isfile(self.art_path):
            try:
                self.art = json.load(open(self.art_path, encoding="utf-8"))
            except (OSError, ValueError):
                self.art = {}

    def rescan(self):
        games = scan_library(self.cfg)
        with self.lock:
            self.games = games
        try:
            os.makedirs(self.cfg["data_dir"], exist_ok=True)
            with open(self.index_path, "w", encoding="utf-8") as f:
                json.dump(games, f)
        except OSError:
            pass
        return games

    def find(self, system, file):
        with self.lock:
            for g in self.games:
                if g["system"] == system and g["file"] == file:
                    return g
        return None

    def rom_path(self, game):
        path = os.path.normpath(os.path.join(
            self.cfg["rom_root"], game["folder"], game["file"]))
        if not path.startswith(self.cfg["rom_root"] + os.sep):
            return None
        return path


# ---------------------------------------------------------------- art
def _norm(s):
    s = re.sub(r"\([^)]*\)", "", s.lower())
    s = re.sub(r"\[[^\]]*\]", "", s).replace("&", "and")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def _variants(game):
    out = set()
    for raw in (game["title"], os.path.splitext(game["file"])[0]):
        t = re.sub(r"[\(\[].*?[\)\]]", "", raw).strip()
        for x in (t, re.sub(r"^(.*),\s*The$", r"The \1", t),
                  re.sub(r"^The\s+(.*)$", r"\1", t)):
            if _norm(x):
                out.add(_norm(x))
    return out


def _score(name):
    n, s = name.lower(), 0
    for tag, pts in (("(usa)", 50), ("(world)", 40), ("(europe)", 30), ("(japan)", 10)):
        if tag in n:
            s += pts
            break
    if any(b in n for b in ("beta", "proto", "hack", "demo", "sample", "unl", "pirate")):
        s -= 100
    return s


def fetch_art(cfg, lib):
    """Cache boxart/screenshots from libretro-thumbnails for indexed titles.

    Art belongs to its respective owners; it is fetched for the user's own
    library and cached locally only - never redistributed by this server
    beyond the user's network. Disable with art_fetch=false / --no-art-fetch.
    """
    art, jobs = dict(lib.art), []
    for sid, (_, repo, _, _) in SYSTEMS.items():
        games = [g for g in lib.games if g["system"] == sid]
        if not games:
            continue
        try:
            req = urllib.request.Request(
                f"https://api.github.com/repos/libretro-thumbnails/{repo}"
                "/git/trees/master?recursive=1",
                headers={"User-Agent": "knightmare-server"})
            tree = json.load(urllib.request.urlopen(req, timeout=60))["tree"]
        except Exception as e:  # offline / rate-limited: keep existing cache
            log(cfg, f"art: {sid} thumbnail list failed ({e}); cache kept")
            continue
        maps = {}
        for kind in ("Named_Boxarts", "Named_Snaps"):
            m = {}
            for e in tree:
                p = e["path"]
                if p.startswith(kind + "/") and p.lower().endswith(".png"):
                    base = os.path.basename(p)[:-4]
                    key = _norm(base)
                    if key not in m or _score(base) > _score(m[key][0]):
                        m[key] = (base, p)
            maps[kind] = m
        matched = 0
        for g in games:
            entry = {}
            for kind, label in (("Named_Boxarts", "box"), ("Named_Snaps", "snap")):
                hit = next((maps[kind][v] for v in _variants(g)
                            if v in maps[kind]), None)
                if hit:
                    slug = hashlib.md5(f"{sid}|{g['file']}".encode()).hexdigest()[:12]
                    rel = f"art/{sid}/{slug}-{label}.png"
                    entry[label] = rel
                    dst = os.path.join(cfg["art_dir"], sid, f"{slug}-{label}.png")
                    if not os.path.exists(dst):
                        src = (f"https://raw.githubusercontent.com/"
                               f"libretro-thumbnails/{repo}/master/"
                               + urllib.parse.quote(hit[1]))
                        jobs.append((src, dst))
            if entry:
                art[f"{sid}|{g['file']}"] = entry
                matched += 1 if "box" in entry else 0
        log(cfg, f"art: {sid} {matched}/{len(games)} boxarts matched")

    def dl(job):
        src, dst = job
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        try:
            req = urllib.request.Request(src, headers={"User-Agent": "knightmare-server"})
            data = urllib.request.urlopen(req, timeout=60).read()
            with open(dst, "wb") as f:
                f.write(data)
            return 1
        except Exception:
            return 0

    if jobs:
        with concurrent.futures.ThreadPoolExecutor(16) as ex:
            ok = sum(ex.map(dl, jobs))
        log(cfg, f"art: downloaded {ok}/{len(jobs)} images")
    with lib.lock:
        lib.art = art
    try:
        with open(lib.art_path, "w", encoding="utf-8") as f:
            json.dump(art, f)
    except OSError:
        pass
    return art


# ---------------------------------------------------------------- launch
def launch(cfg, lib, system, file, client_ip=None, core_file=None):
    """Temp-copy one ROM to the requesting stick via ADB, launch RetroArch."""
    game = lib.find(system, file)
    if not game:
        return {"ok": False, "error": "not in index"}
    src = lib.rom_path(game)
    if not src or not os.path.isfile(src):
        return {"ok": False, "error": f"ROM not reachable: {src}"}
    stick = cfg["stick"]
    if client_ip and client_ip not in ("127.0.0.1", "::1"):
        stick = f"{client_ip}:5555"  # the TV that asked is the TV that plays
    if not stick:
        return {"ok": False, "error": "no stick configured (set stick / KA_STICK) "
                                      "and client IP unknown"}

    def adb(*args, timeout=120):
        return subprocess.run([cfg["adb"], "-s", stick, *args],
                              capture_output=True, text=True, timeout=timeout)

    log(cfg, f"launch system={system} file={file} stick={stick}")
    try:
        subprocess.run([cfg["adb"], "connect", stick],
                       capture_output=True, text=True, timeout=30)
        adb("shell", "mkdir -p /sdcard/ROMs/temp && rm -f /sdcard/ROMs/temp/*")
        r = adb("push", src, "/sdcard/ROMs/temp/", timeout=600)
        if r.returncode != 0:
            err = "ADB push failed: " + ((r.stderr or "") + (r.stdout or ""))[-400:]
            log(cfg, "FAIL " + err)
            return {"ok": False, "error": err}
        allowed = {c["file"] for c in CORE_CATALOG if c["system"] == system}
        chosen = core_file if core_file in allowed else SYSTEMS[system][3]
        rom = "/sdcard/ROMs/temp/" + file
        rom_q = "'" + rom.replace("'", "'\\''") + "'"  # device shell splits bare paths
        adb("shell", "am", "force-stop", "com.retroarch.ra32")
        r = adb("shell", "am", "start", "-n", RETROARCH_ACTIVITY,
                "--es", "ROM", rom_q,
                "--es", "LIBRETRO", CORE_DIR + chosen,
                "--es", "CONFIGFILE",
                "/sdcard/Android/data/com.retroarch.ra32/files/retroarch.cfg",
                "--es", "QUITFOCUS", ARCADE_ACTIVITY)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"ok": False, "error": f"ADB unavailable ({cfg['adb']}): {e}"}
    out = ((r.stdout or "") + (r.stderr or ""))[-400:]
    log(cfg, f"am start rc={r.returncode} out={out}")
    if r.returncode != 0 or "Error" in out:
        return {"ok": False, "error": f"RetroArch start failed (rc={r.returncode}): {out}",
                "rom": rom}
    return {"ok": True, "error": "", "rom": rom,
            "core_hint": next((c["name"] for c in CORE_CATALOG
                               if c["file"] == chosen), SYSTEMS[system][2]),
            "out": out}


# ---------------------------------------------------------------- http
SETUP_PAGE = """<!doctype html><meta charset=utf-8>
<title>Knightmare Server</title>
<body style="background:#0a0a12;color:#e8e0f0;font-family:Georgia,serif;
text-align:center;padding:12vh 8vw">
<h1 style="letter-spacing:.3em">&#9670; KNIGHTMARE SERVER</h1>
<p id=s>Checking library&hellip;</p>
<p style="opacity:.7">Point the Knightmare Arcade app at this address
(Settings &rarr; Your Game Server), or drop the app <code>ui/</code> folder
beside <code>arcade.py</code> to serve the full menu here.</p>
<script>fetch('/api/health').then(r=>r.json()).then(j=>{
document.getElementById('s').textContent=j.games+' games indexed from '+
j.rom_root+(j.rom_root_exists?'':' (folder not found - check config.json)')+
' - server v'+j.version}).catch(e=>{
document.getElementById('s').textContent='Server error: '+e})</script>"""


def make_handler(cfg, lib):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def end_headers(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, X-KA-Token")
            self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
            super().end_headers()

        def send_json(self, obj, code=200):
            body = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def send_path(self, path, cache=False):
            if not os.path.isfile(path):
                self.send_response(404)
                self.end_headers()
                return
            ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
            if path.endswith(".html"):
                ctype = "text/html; charset=utf-8"
            with open(path, "rb") as f:
                data = f.read()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            if cache:
                self.send_header("Cache-Control", "public, max-age=86400")
            self.end_headers()
            self.wfile.write(data)

        def safe_join(self, root, rel):
            full = os.path.normpath(os.path.join(root, rel))
            return full if full.startswith(os.path.abspath(root) + os.sep) else None

        def authorized(self):
            return not cfg["token"] or self.headers.get("X-KA-Token") == cfg["token"]

        def do_OPTIONS(self):
            self.send_response(204)
            self.end_headers()

        def do_GET(self):
            p = urllib.parse.urlparse(self.path).path
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if p in ("/", "/index.html"):
                ui = os.path.join(cfg["ui_dir"], "index.html") if cfg["ui_dir"] else ""
                if ui and os.path.isfile(ui):
                    self.send_path(ui)
                else:
                    body = SETUP_PAGE.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
            elif p == "/api/health":
                counts = {}
                for g in lib.games:
                    counts[g["system"]] = counts.get(g["system"], 0) + 1
                self.send_json({"ok": True, "version": VERSION,
                                "games": len(lib.games), "systems": counts,
                                "rom_root": cfg["rom_root"],
                                "rom_root_exists": os.path.isdir(cfg["rom_root"]),
                                "art_entries": len(lib.art)})
            elif p == "/api/cores":
                self.send_json(cores_payload())
            elif p == "/api/index":
                self.send_json([{k: g[k] for k in ("system", "title", "file", "size")}
                                for g in lib.games])
            elif p == "/api/art":
                self.send_json(lib.art)
            elif p == "/api/rom":  # stream one indexed ROM (native-app cache fill)
                game = lib.find(q.get("system", [""])[0], q.get("file", [""])[0])
                path = lib.rom_path(game) if game else None
                if path and os.path.isfile(path):
                    self.send_path(path)
                else:
                    self.send_json({"ok": False, "error": "not in index"}, 404)
            elif p.startswith("/art/"):
                full = self.safe_join(cfg["art_dir"],
                                      urllib.parse.unquote(p[len("/art/"):]))
                # UI art (logo/consoles) lives in ui/art; cached covers in art_dir
                if not (full and os.path.isfile(full)) and cfg["ui_dir"]:
                    full = self.safe_join(os.path.join(cfg["ui_dir"], "art"),
                                          urllib.parse.unquote(p[len("/art/"):]))
                if full:
                    self.send_path(full, cache=True)
                else:
                    self.send_response(404)
                    self.end_headers()
            elif cfg["ui_dir"] and p.startswith(("/consoles/",)) or \
                    (cfg["ui_dir"] and p.endswith(".svg") and "/" not in p[1:]):
                full = self.safe_join(cfg["ui_dir"], urllib.parse.unquote(p.lstrip("/")))
                if full:
                    self.send_path(full, cache=True)
                else:
                    self.send_response(404)
                    self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

        def do_POST(self):
            p = urllib.parse.urlparse(self.path).path
            if p in ("/api/cores/download", "/api/cores/remove", "/api/cores/update"):
                self.send_json({"ok": False, "bridge": False,
                                "error": "Core install/remove runs in the Arcade "
                                         "app on the TV (native bridge), not the server."}, 501)
                return
            if p not in ("/api/launch", "/api/rescan", "/api/fetch-art"):
                self.send_response(404)
                self.end_headers()
                return
            if not self.authorized():
                self.send_json({"ok": False, "error": "bad or missing X-KA-Token"}, 401)
                return
            n = int(self.headers.get("Content-Length", 0))
            try:
                req = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                req = {}
            if p == "/api/rescan":
                self.send_json({"ok": True, "games": len(lib.rescan())})
            elif p == "/api/fetch-art":
                threading.Thread(target=fetch_art, args=(cfg, lib),
                                 daemon=True).start()
                self.send_json({"ok": True, "started": True})
            else:
                self.send_json(launch(cfg, lib, req.get("system", ""),
                                      req.get("file", ""),
                                      self.client_address[0], req.get("core")))

    return H


def main(argv=None):
    ap = argparse.ArgumentParser(description="Knightmare Server")
    ap.add_argument("--config", help="path to config.json")
    ap.add_argument("--rom-root")
    ap.add_argument("--port", type=int)
    ap.add_argument("--bind")
    ap.add_argument("--adb")
    ap.add_argument("--stick", help="default stick host:port, e.g. 192.168.1.140:5555")
    ap.add_argument("--art-dir")
    ap.add_argument("--ui-dir")
    ap.add_argument("--no-art-fetch", action="store_true")
    ap.add_argument("--fetch-art", action="store_true",
                    help="fetch art cache once and exit")
    ap.add_argument("--rescan", action="store_true",
                    help="rebuild index.json and exit")
    cli = ap.parse_args(argv)
    cfg = load_config(cli)
    os.makedirs(cfg["data_dir"], exist_ok=True)
    lib = Library(cfg)
    log(cfg, f"Knightmare Server v{VERSION}: {len(lib.games)} games from "
             f"{cfg['rom_root']}"
             + ("" if os.path.isdir(cfg["rom_root"]) else " (FOLDER NOT FOUND)"))
    if cli.rescan:
        return 0
    if cli.fetch_art:
        fetch_art(cfg, lib)
        return 0
    if cfg["art_fetch"]:
        threading.Thread(target=fetch_art, args=(cfg, lib), daemon=True).start()
    server = ThreadingHTTPServer((cfg["bind"], cfg["port"]), make_handler(cfg, lib))
    log(cfg, f"listening on http://{cfg['bind']}:{cfg['port']} "
             f"(ui: {cfg['ui_dir'] or 'setup page'})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
