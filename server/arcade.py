#!/usr/bin/env python3
"""Knightmare Arcade - network ROM launcher. Serves index/UI, on launch copies single ROM NAS->stick temp via ADB, starts RetroArch."""
import json, os, subprocess, urllib.parse, urllib.request, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(BASE, "index.json")
ADB = os.environ.get("ARCADE_ADB", r"C:\Users\Adam\AppData\Local\Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools\adb.exe")
STICK = "192.168.1.140:5555"
NAS = r"\\192.168.1.3\Entrance\Games\Retropie\roms"
FALLBACK = os.environ.get("ARCADE_FALLBACK","")  # e.g. http://192.168.1.2:8790 (Leviathan ROM source)
CORES = {"gb":"Gambatte","nes":"FCEUmm","snes":"Snes9x - Current","megadrive":"Genesis Plus GX","gba":"mGBA","n64":"Mupen64Plus-Next","psx":"PCSX ReARMed","Atari Jaguar":"Virtual Jaguar"}
CORE_SO = {"gb":"gambatte_libretro_android.so","nes":"fceumm_libretro_android.so","snes":"snes9x_libretro_android.so","megadrive":"genesis_plus_gx_libretro_android.so","gba":"mgba_libretro_android.so","n64":"mupen64plus_next_gles3_libretro_android.so","psx":"pcsx_rearmed_libretro_android.so","Atari Jaguar":"virtualjaguar_libretro_android.so"}
CORE_DIR = "/data/data/com.retroarch.ra32/cores/"
# N64/Jaguar cores are missing from RetroArch private dir on the sticks;
# buildbot .so files are pushed to sdcard instead (demo fix 2026-12-23).
SD_CORE_DIR = "/sdcard/RetroArch/cores/"
SD_CORE_SYSTEMS = {"n64", "Atari Jaguar"}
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


def adb(*args, timeout=120, stick=None):
    return subprocess.run([ADB,"-s",stick or STICK,*args],capture_output=True,text=True,timeout=timeout)

def log(msg):
    try:
        with open(os.path.join(BASE,"launch.log"),"a",encoding="utf-8") as f:
            f.write(datetime.datetime.now().isoformat()+" "+msg+"\n")
    except Exception: pass

def launch(system, file, client_ip=None, core_file=None):
    stick=(client_ip+":5555") if client_ip and client_ip not in ("127.0.0.1","::1") else STICK
    log(f"launch system={system} file={file}")
    src = os.path.join(NAS, system, file)
    if not os.path.isfile(src):
        log("FAIL nas unreachable "+src)
        return {"ok":False,"error":"ROM not reachable on NAS: "+src}
    c = subprocess.run([ADB,"connect",stick],capture_output=True,text=True,timeout=30)
    adb("shell","mkdir -p /sdcard/ROMs/temp && rm -f /sdcard/ROMs/temp/*",stick=stick)
    r = adb("push",src,"/sdcard/ROMs/temp/",timeout=600,stick=stick)
    if r.returncode != 0:
        err="ADB push failed: "+((r.stderr or "")+(r.stdout or ""))[-400:]
        log("FAIL "+err); return {"ok":False,"error":err}
    rom = "/sdcard/ROMs/temp/"+file
    # device shell splits on spaces/brackets: single-quote the ROM path
    rom_q = "'" + rom.replace("'","'\\''") + "'"
    adb("shell","am","force-stop","com.retroarch.ra32",stick=stick)
    allowed = {c["file"] for c in CORE_CATALOG if c["system"]==system}
    chosen = core_file if core_file in allowed else CORE_SO.get(system,"")
    core = (SD_CORE_DIR if system in SD_CORE_SYSTEMS else CORE_DIR) + chosen
    r = adb("shell","am","start","-n","com.retroarch.ra32/com.retroarch.browser.retroactivity.RetroActivityFuture","--es","ROM",rom_q,"--es","LIBRETRO",core,"--es","CONFIGFILE","/sdcard/Android/data/com.retroarch.ra32/files/retroarch.cfg","--es","QUITFOCUS","com.knightmare.arcade/com.knightmare.arcade.MainActivity",stick=stick)
    out=((r.stdout or "")+(r.stderr or ""))[-400:]
    log(f"am start rc={r.returncode} out={out}")
    if r.returncode != 0 or "Error" in out:
        return {"ok":False,"error":"RetroArch start failed (rc=%s): %s"%(r.returncode,out),"rom":rom}
    return {"ok":True,"error":"","rom":rom,"core_hint":next((c["name"] for c in CORE_CATALOG if c["file"]==chosen),CORES.get(system,"")),"out":out}

class H(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def send_file(self,path,ctype):
        if not os.path.isfile(path):
            body=b"{}";self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body);return
        data=open(path,'rb').read()
        self.send_response(200);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin","*")
        self.send_header("Access-Control-Allow-Headers","Content-Type")
        self.send_header("Access-Control-Allow-Methods","GET,POST,OPTIONS")
        super().end_headers()
    def handle_one_request(self):
        try: super().handle_one_request()
        except Exception:
            import traceback; log("handler crash\n"+traceback.format_exc())
    def do_OPTIONS(self):
        self.send_response(204);self.end_headers()
    def do_GET(self):
        p=urllib.parse.urlparse(self.path).path
        if p in ("/","/index.html"): self.send_file(os.path.join(BASE,"index.html"),"text/html; charset=utf-8")
        elif p=="/api/index": self.send_file(INDEX,"application/json")
        elif p=="/api/art": self.send_file(os.path.join(BASE,"art.json"),"application/json")
        elif p.endswith(".svg") and "/" not in p[1:]:
            full=os.path.join(BASE,p[1:])
            if os.path.isfile(full): self.send_file(full,"image/svg+xml")
            else: self.send_response(404);self.end_headers()
        elif p.startswith("/descent/"):
            rel=urllib.parse.unquote(p[len("/descent/"):]) or "index.html"
            full=os.path.normpath(os.path.join(BASE,"descent",rel))
            if full.startswith(os.path.join(BASE,"descent")) and os.path.isfile(full):
                ctype="text/html" if full.endswith(".html") else "application/javascript" if full.endswith(".js") else "application/wasm" if full.endswith(".wasm") else "image/png" if full.endswith(".png") else "application/octet-stream"
                data=open(full,'rb').read()
                self.send_response(200);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(data)))
                self.send_header("Cross-Origin-Opener-Policy","same-origin");self.send_header("Cross-Origin-Embedder-Policy","require-corp");self.send_header("Cache-Control","no-cache")
                self.end_headers();self.wfile.write(data)
            else: self.send_response(404);self.end_headers()
        elif p.startswith("/art/") or p.startswith("/consoles/"):
            rel=urllib.parse.unquote(p.lstrip("/"))
            full=os.path.normpath(os.path.join(BASE,rel))
            if full.startswith(BASE) and os.path.isfile(full):
                ctype="image/png" if full.endswith(".png") else "image/webp" if full.endswith(".webp") else "image/jpeg" if full.endswith((".jpg",".jpeg")) else "image/svg+xml"
                data=open(full,'rb').read()
                self.send_response(200);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","public, max-age=300, must-revalidate");self.end_headers();self.wfile.write(data)
            else: self.send_response(404);self.end_headers()
        elif p=="/api/rom":
            # M2 embedded playback: stream one indexed ROM to the Arcade app,
            # which caches it locally and plays it in-process (no RetroArch).
            # Validated against the index — no arbitrary paths.
            q=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            system=(q.get("system") or [""])[0]; file=(q.get("file") or [""])[0]
            games=json.load(open(INDEX))
            match=[g for g in games if g["system"]==system and g["file"]==file]
            src=os.path.join(NAS,system,file) if match else ""
            if match and not os.path.isfile(src) and FALLBACK:
                # NAS not reachable from this host (e.g. CashSurface SYSTEM
                # task): proxy the single ROM from the fallback server.
                u=FALLBACK+"/api/rom?system="+urllib.parse.quote(system)+"&file="+urllib.parse.quote(file)
                try:
                    with urllib.request.urlopen(u,timeout=120) as r:
                        data=r.read()
                    self.send_response(200);self.send_header("Content-Type","application/octet-stream")
                    self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data);return
                except Exception as e:
                    log(f"rom proxy fail {e}")
            if not match or not os.path.isfile(src):
                body=json.dumps({"ok":False,"error":"ROM not in index or not reachable"}).encode()
                self.send_response(404);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body)
            else:
                log(f"rom stream system={system} file={file} to {self.client_address[0]}")
                self.send_response(200)
                self.send_header("Content-Type","application/octet-stream")
                self.send_header("Content-Length",str(os.path.getsize(src)))
                self.end_headers()
                with open(src,"rb") as f:
                    while True:
                        chunk=f.read(262144)
                        if not chunk: break
                        self.wfile.write(chunk)
        elif p=="/api/cores":
            body=json.dumps(cores_payload()).encode()
            self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body)
        elif p=="/api/health":
            body=json.dumps({"ok":True,"games":len(json.load(open(INDEX)))}).encode()
            self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body)
        else: self.send_response(404);self.end_headers()
    def do_POST(self):
        path=urllib.parse.urlparse(self.path).path
        if path in ("/api/cores/download","/api/cores/remove","/api/cores/update"):
            body=json.dumps({"ok":False,"bridge":False,"error":"Core install/remove runs in the Arcade app on the TV (native bridge), not the server."}).encode()
            self.send_response(501);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body);return
        if path!="/api/launch":
            self.send_response(404);self.end_headers();return
        n=int(self.headers.get("Content-Length",0))
        req=json.loads(self.rfile.read(n) or b"{}")
        # validate against index - no arbitrary paths
        games=json.load(open(INDEX))
        match=[g for g in games if g["system"]==req.get("system") and g["file"]==req.get("file")]
        res=launch(req["system"],req["file"],self.client_address[0],req.get("core")) if match else {"ok":False,"error":"not in index"}
        body=json.dumps(res).encode()
        self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body)

if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",8790),H).serve_forever()
