#!/usr/bin/env python3
"""Knightmare Arcade - network ROM launcher. Serves index/UI, on launch copies single ROM NAS->stick temp via ADB, starts RetroArch."""
import json, os, subprocess, urllib.parse, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
INDEX = os.path.join(BASE, "index.json")
ADB = os.environ.get("ARCADE_ADB", r"C:\Users\Adam\AppData\Local\Microsoft\WinGet\Packages\Google.PlatformTools_Microsoft.Winget.Source_8wekyb3d8bbwe\platform-tools\adb.exe")
STICK = "192.168.1.140:5555"
NAS = r"\\192.168.1.3\Entrance\Games\Retropie\roms"
CORES = {"gb":"Gambatte","nes":"FCEUmm","snes":"Snes9x - Current","megadrive":"Genesis Plus GX","gba":"mGBA","n64":"Mupen64Plus-Next","psx":"PCSX ReARMed","Atari Jaguar":"Virtual Jaguar"}
CORE_SO = {"gb":"gambatte_libretro_android.so","nes":"fceumm_libretro_android.so","snes":"snes9x_libretro_android.so","megadrive":"genesis_plus_gx_libretro_android.so","gba":"mgba_libretro_android.so","n64":"mupen64plus_next_gles3_libretro_android.so","psx":"pcsx_rearmed_libretro_android.so","Atari Jaguar":"virtualjaguar_libretro_android.so"}
CORE_DIR = "/data/data/com.retroarch.ra32/cores/"

def adb(*args, timeout=120, stick=None):
    return subprocess.run([ADB,"-s",stick or STICK,*args],capture_output=True,text=True,timeout=timeout)

def log(msg):
    try:
        with open(os.path.join(BASE,"launch.log"),"a",encoding="utf-8") as f:
            f.write(datetime.datetime.now().isoformat()+" "+msg+"\n")
    except Exception: pass

def launch(system, file, client_ip=None):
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
    core = CORE_DIR + CORE_SO.get(system,"")
    r = adb("shell","am","start","-n","com.retroarch.ra32/com.retroarch.browser.retroactivity.RetroActivityFuture","--es","ROM",rom_q,"--es","LIBRETRO",core,"--es","CONFIGFILE","/sdcard/Android/data/com.retroarch.ra32/files/retroarch.cfg","--es","QUITFOCUS","com.knightmare.arcade/com.knightmare.arcade.MainActivity",stick=stick)
    out=((r.stdout or "")+(r.stderr or ""))[-400:]
    log(f"am start rc={r.returncode} out={out}")
    if r.returncode != 0 or "Error" in out:
        return {"ok":False,"error":"RetroArch start failed (rc=%s): %s"%(r.returncode,out),"rom":rom}
    return {"ok":True,"error":"","rom":rom,"core_hint":CORES.get(system,""),"out":out}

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
        elif p.startswith("/art/") or p.startswith("/consoles/"):
            rel=urllib.parse.unquote(p.lstrip("/"))
            full=os.path.normpath(os.path.join(BASE,rel))
            if full.startswith(BASE) and os.path.isfile(full):
                ctype="image/png" if full.endswith(".png") else "image/webp" if full.endswith(".webp") else "image/jpeg" if full.endswith((".jpg",".jpeg")) else "image/svg+xml"
                data=open(full,'rb').read()
                self.send_response(200);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(data)));self.send_header("Cache-Control","public, max-age=86400");self.end_headers();self.wfile.write(data)
            else: self.send_response(404);self.end_headers()
        elif p=="/api/health":
            body=json.dumps({"ok":True,"games":len(json.load(open(INDEX)))}).encode()
            self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body)
        else: self.send_response(404);self.end_headers()
    def do_POST(self):
        if urllib.parse.urlparse(self.path).path!="/api/launch":
            self.send_response(404);self.end_headers();return
        n=int(self.headers.get("Content-Length",0))
        req=json.loads(self.rfile.read(n) or b"{}")
        # validate against index - no arbitrary paths
        games=json.load(open(INDEX))
        match=[g for g in games if g["system"]==req.get("system") and g["file"]==req.get("file")]
        res=launch(req["system"],req["file"],self.client_address[0]) if match else {"ok":False,"error":"not in index"}
        body=json.dumps(res).encode()
        self.send_response(200);self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(body)

if __name__=="__main__":
    ThreadingHTTPServer(("0.0.0.0",8790),H).serve_forever()
