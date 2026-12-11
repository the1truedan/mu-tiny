#!/usr/bin/env python3
"""mu_lan.py: who else is on the LAN, for the DEK menu's VHS tape ("DAYS LATE = N", Dan 12/02) and DANPARTY.
Every node running it says "MUTINY1 <hostname>" by UDP broadcast every 5 s and listens for the others.
Every 30 s it asks each candidate Tdarr server (TDARR list + every peer seen) for its status and node count.
Writes /tmp/mu_lan.txt (atomic) every 2 s, read by dekmenu and mu_menu.py once a second:
  M <uptime s> <READY|BUSY> <RAM GB>                         this node (Dan 12/11: uptime + nodes ready for compute jobs)
  P <HOST> <ip> <seconds since last heard> <uptime s> <READY|BUSY|?> <RAM GB>
Beacon "MUTINY2 <host> <uptime s> <READY|BUSY> <RAM GB>"; an old node's "MUTINY1 <host>" still counts (state ?).
Second datagram "MUSTAT <host> <best GFLOPS> <best LLM tok/s>" (0 = not measured) from reports/<host>.caps.json, for the FLEET race
board on mu_home.py (Dan 12/11 "GFLOPS all the mothballed units, tok/s speed run race"); old nodes ignore it. Written as
  S <HOST> <GFLOPS> <tok/s>
BUSY = a mu_job step, a bench, or a screen hold (/run/mu-hold) is running; READY = free for a compute job.
  T <host:port> <nodes or ?>
One process, stdlib only, sleeps in select(): no measurable CPU. Peer names are untrusted: A-Z 0-9 - . only, 24 chars.
Env: MU_LAN_PORT=47474  TDARR="192.168.1.2:8266 other:8266"  MU_LAN_OUT=/tmp/mu_lan.txt
Run: python3 -I mu_lan.py   (mu_dek.sh starts it once; /tmp/mu_lan.pid keeps it single)

P.H.O.N.E.M.E.S. (Dan 12/02): the node also "phones home" its screen, view only, on HTTP :47475, for the grid viewer
(tools/phonemes/phonemes.py, on the NUC's monitor and in a browser). Nothing runs until someone asks: each request starts
one ffmpeg that reads the frame the display already shows (kmsgrab) and shrinks it on the Intel/AMD video engine (VA-API).
  /shot.jpg|png|raw?w=&h=     one frame (raw = BGRX bytes, the NUC framebuffer's own format: no decode on the viewer)
  /stream.raw?w=&h=&fps=      raw frames back to back until the viewer hangs up
  /font                       the kit's 8x8 font (96 glyphs) for the viewer's labels
Refuses (503 BENCH) while a benchmark runs, so watching never skews the numbers. At most 2 streams at once.
Needs root (kmsgrab): mu_dek.sh runs as root. LAN only, read only, no input."""
import glob, json, os, re, select, socket, subprocess, sys, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("MU_LAN_PORT", "47474"))
OUT = os.environ.get("MU_LAN_OUT", "/tmp/mu_lan.txt")
TDARR = os.environ.get("TDARR", "192.168.1.2:8266").split()
SAY, WRITE, TD, GONE = 5, 2, 30, 20     # seconds: beacon, file, Tdarr check, forget a silent peer

def clean(s): return re.sub(r"[^A-Z0-9.-]", "", s.upper())[:24] or "?"

def uptime():
    try: return int(float(open("/proc/uptime").read().split()[0]))
    except (OSError, ValueError, IndexError): return 0

def ram_gb():
    try:
        for l in open("/proc/meminfo"):
            if l.startswith("MemTotal:"): return max(1, round(int(l.split()[1]) / 1048576))
    except (OSError, ValueError): pass
    return 0

def my_stats():   # (best GFLOPS, best LLM generate tok/s) from this node's compute report; 0 = not measured
    try: c = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "reports", socket.gethostname() + ".caps.json")))
    except (OSError, ValueError): return 0.0, 0.0
    g = [v for v in ((c.get("gpu_math") or {}).get("gles2_gflops"), (c.get("gpu_math") or {}).get("opencl_gflops"), (c.get("gpu_math") or {}).get("glcompute_gflops")) if v]
    t = [float(x) for l in (c.get("measured") or {}).get("llm", []) for x in re.findall(r"generate ([\d.]+) tok/s", str(l))]
    return round(max(g), 2) if g else 0.0, round(max(t), 2) if t else 0.0

def state():   # READY = free for a compute job; BUSY = a job step, bench or screen hold is running
    if os.path.exists("/run/mu-hold"): return "BUSY"
    if bench_on(): return "BUSY"
    for p in os.listdir("/proc"):
        if not p.isdigit(): continue
        try: cl = open(f"/proc/{p}/cmdline", "rb").read()
        except OSError: continue
        if b"mu_job.sh" in cl or b"llama-bench" in cl or b"llama-cli" in cl: return "BUSY"
    return "READY"

def tdarr(hp):
    try:
        with urllib.request.urlopen(f"http://{hp}/api/v2/status", timeout=1) as r:
            if r.status != 200: return None
    except Exception: return None
    try:   # node list: untested against a live server, so a failure shows "?" not a wrong count
        with urllib.request.urlopen(f"http://{hp}/api/v2/get-nodes", timeout=1) as r:
            n = json.loads(r.read(1 << 20)); return str(len(n)) if isinstance(n, (dict, list)) else "?"
    except Exception: return "?"

HPORT = int(os.environ.get("PHONEMES_PORT", "47475"))
KIT = os.path.dirname(os.path.abspath(__file__))
STREAMS = threading.BoundedSemaphore(2)

def grab_dev():   # the card that drives a connected panel, with a VA-API driver
    for c in range(4):
        d = f"/sys/class/drm/card{c}"
        try: drv = os.path.basename(os.path.realpath(d + "/device/driver"))
        except OSError: continue
        if drv not in ("i915", "amdgpu"): continue
        for st in glob.glob(d + "-*/status"):
            try:
                if open(st).read().strip() == "connected": return f"/dev/dri/card{c}"
            except OSError: pass
    return None

def bench_on():
    if os.path.exists("/tmp/phonemes.hold"): return True
    for p in os.listdir("/proc"):
        if not p.isdigit(): continue
        try: cl = open(f"/proc/{p}/cmdline", "rb").read()
        except OSError: continue
        if any(k in cl for k in (b"dek_bench.sh", b"mu_tune.sh", b"matrix.sh", b"doombench.sh")): return True
    return False

def ffmpeg(dev, w, h, fps, fmt, frames):
    # -probesize 32 -analyzeduration 0: input probing held the first frame ~10 s at low fps; -r on streams paces output (Acer 12/03)
    vf = f"hwmap=derive_device=vaapi,scale_vaapi=w={w}:h={h}:format=nv12,hwdownload,format=nv12"
    out = {"raw": ["-f", "rawvideo", "-pix_fmt", "bgr0"], "jpg": ["-f", "image2pipe", "-c:v", "mjpeg", "-q:v", "4"],
           "png": ["-f", "image2pipe", "-c:v", "png"]}[fmt]
    cmd = ["ffmpeg", "-loglevel", "error", "-nostdin", "-device", dev, "-probesize", "32", "-analyzeduration", "0", "-f", "kmsgrab"] + ([] if frames else ["-framerate", str(fps)]) + ["-i", "-",
           "-vf", vf] + (["-frames:v", str(frames)] if frames else ["-r", str(fps)]) + out + ["-"]
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)

class Phone(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def no(self, code, msg):
        self.send_response(code); self.send_header("Content-Type", "text/plain"); self.send_header("Access-Control-Allow-Origin", "*"); self.end_headers(); self.wfile.write(msg.encode())
    def do_GET(self):
        u = urllib.parse.urlsplit(self.path); q = urllib.parse.parse_qs(u.query)
        def num(k, d, lo, hi):
            try: v = int(q.get(k, [d])[0])
            except ValueError: v = d
            return max(lo, min(hi, v))
        w, h, fps = num("w", 640, 64, 1920) // 2 * 2, num("h", 360, 64, 1080) // 2 * 2, num("fps", 1, 1, 15)
        if u.path.startswith(("/cam.", "/mic.")): return self.cm(u.path, q)
        if u.path == "/font":
            try: b = open(os.path.join(KIT, "fsr", "font8x8.bin"), "rb").read(768)
            except OSError: return self.no(404, "NO FONT")
            self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); return self.wfile.write(b)
        m = re.fullmatch(r"/(shot|stream)\.(jpg|png|raw)", u.path)
        if not m or (m.group(1) == "stream" and m.group(2) != "raw"): return self.no(404, "?")
        dev = grab_dev()
        if not dev: return self.no(503, "NO PANEL")
        if bench_on(): return self.no(503, "BENCH")
        if m.group(1) == "shot":
            p = ffmpeg(dev, w, h, 1, m.group(2), 1)
            try: b, _ = p.communicate(timeout=20)
            except subprocess.TimeoutExpired: p.kill(); p.wait(); b = b""
            if not b: return self.no(503, "NO FRAME")
            self.send_response(200); self.send_header("Content-Type", {"jpg": "image/jpeg", "png": "image/png", "raw": "application/octet-stream"}[m.group(2)])
            self.send_header("X-Frame", f"{w} {h}"); self.send_header("Content-Length", str(len(b))); self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers(); return self.wfile.write(b)
        if not STREAMS.acquire(blocking=False): return self.no(503, "BUSY")
        p = ffmpeg(dev, w, h, fps, "raw", 0); n = w * h * 4; t_check = time.monotonic() + 5
        try:
            self.send_response(200); self.send_header("Content-Type", "application/octet-stream"); self.send_header("X-Frame", f"{w} {h}"); self.end_headers()
            while True:
                b = p.stdout.read(n)
                if len(b) < n: break
                self.wfile.write(b)
                if time.monotonic() > t_check:
                    if bench_on(): break
                    t_check = time.monotonic() + 5
        except (BrokenPipeError, ConnectionResetError, OSError): pass
        finally:
            p.kill(); p.wait(); STREAMS.release()

    # C M (Dan 12/04 "hold c the hold m for 4.2 seconds, the webcam and mic turn on as sharable device"): camera + mic on the LAN,
    # only while the switch is ON (/run/mu_cm.on), only to private addresses, only with ?t=<kit>/cm_token. Every request is logged
    # (mu_cm_share); nothing is stored on the node. /cam.jpg one frame, /cam.mjpg live (MJPEG, <=15 fps), /mic.wav?s=N (1-30 s, 16 kHz mono).
    def cm(self, path, q):
        ip = self.client_address[0]
        if not (ip.startswith(("192.168.", "10.", "127.")) or re.match(r"172\.(1[6-9]|2\d|3[01])\.", ip)): return self.no(403, "LAN ONLY")
        if not os.path.exists("/run/mu_cm.on"): return self.no(503, "C M OFF")
        try: tok = open(os.path.join(KIT, "cm_token")).read().strip()
        except OSError: return self.no(503, "NO TOKEN")
        if not tok or q.get("t", [""])[0] != tok: return self.no(403, "TOKEN")
        subprocess.run(["logger", "-t", "mu_cm_share", f"{ip} {path}"])
        cams = sorted(glob.glob("/dev/video*"))
        if path in ("/cam.jpg", "/cam.mjpg"):
            if not cams: return self.no(503, "NO CAMERA")
            if path == "/cam.jpg":
                p = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "v4l2", "-i", cams[0], "-frames:v", "1", "-f", "mjpeg", "-"], capture_output=True, timeout=20)
                if not p.stdout: return self.no(503, "NO FRAME")
                self.send_response(200); self.send_header("Content-Type", "image/jpeg"); self.send_header("Content-Length", str(len(p.stdout))); self.end_headers(); return self.wfile.write(p.stdout)
            if not STREAMS.acquire(blocking=False): return self.no(503, "BUSY")
            p = subprocess.Popen(["ffmpeg", "-nostdin", "-loglevel", "error", "-f", "v4l2", "-i", cams[0], "-r", "15", "-f", "mpjpeg", "-boundary_tag", "mucm", "-"], stdout=subprocess.PIPE)
            try:
                self.send_response(200); self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=mucm"); self.end_headers()
                while os.path.exists("/run/mu_cm.on"):          # switch OFF ends every open stream
                    b = p.stdout.read(65536)
                    if not b: break
                    self.wfile.write(b)
            except OSError: pass
            finally: p.kill(); p.wait(); STREAMS.release()
            return
        if path == "/mic.wav":
            try: sec = max(1, min(30, int(q.get("s", ["5"])[0])))
            except ValueError: sec = 5
            mc = sorted(glob.glob("/dev/snd/pcmC*D*c"))
            if not mc: return self.no(503, "NO MIC")
            cd = re.match(r".*pcmC(\d+)D(\d+)c", mc[0])
            p = subprocess.run(["arecord", "-q", "-D", f"plughw:{cd.group(1)},{cd.group(2)}", "-f", "S16_LE", "-r", "16000", "-c", "1", "-d", str(sec), "-t", "wav", "-"], capture_output=True, timeout=sec + 10)
            if not p.stdout: return self.no(503, "NO MIC")
            self.send_response(200); self.send_header("Content-Type", "audio/wav"); self.send_header("Content-Length", str(len(p.stdout))); self.end_headers(); return self.wfile.write(p.stdout)
        return self.no(404, "?")

def serve():
    try: ThreadingHTTPServer(("", HPORT), Phone).serve_forever()
    except OSError: pass     # port taken: the beacon keeps working without the screen

def main():
    pid = "/tmp/mu_lan.pid"
    try:
        old = int(open(pid).read()); os.kill(old, 0)
        if b"mu_lan" in open(f"/proc/{old}/cmdline", "rb").read(): return 0   # already running
    except (OSError, ValueError): pass
    open(pid, "w").write(str(os.getpid()))
    me = clean(socket.gethostname())
    threading.Thread(target=serve, daemon=True).start()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.bind(("", PORT))
    peers, clusters = {}, {}     # ip -> (host, last heard, uptime then, state, RAM GB); host:port -> nodes
    st, ram = "READY", ram_gb()
    t_say = t_write = t_td = t_stat = 0.0; stats, mystat = {}, (0.0, 0.0)
    while True:
        now = time.monotonic()
        if now >= t_say:
            st = state()
            if now >= t_stat: mystat, t_stat = my_stats(), now + 60
            try:
                s.sendto(f"MUTINY2 {me} {uptime()} {st} {ram}".encode(), ("255.255.255.255", PORT))
                s.sendto(f"MUSTAT {me} {mystat[0]:g} {mystat[1]:g}".encode(), ("255.255.255.255", PORT))
            except OSError: pass     # no network yet: keep trying
            t_say = now + SAY
        if now >= t_td:
            clusters = {}
            for hp in dict.fromkeys(TDARR + [f"{ip}:8266" for ip in peers]):
                n = tdarr(hp)
                if n is not None: clusters[hp] = n
            t_td = time.monotonic() + TD
        if now >= t_write:
            for ip in [ip for ip, v in peers.items() if now - v[1] > GONE]: del peers[ip]
            lines = [f"M {uptime()} {st} {ram}"]
            lines += [f"P {h} {ip} {int(now - t)} {up + int(now - t) if up >= 0 else -1} {ps} {pr}" for ip, (h, t, up, ps, pr) in sorted(peers.items())[:16]]
            lines += [f"S {h} {g:g} {t:g}" for h, (g, t) in list(stats.items())[:32]]
            lines += [f"T {re.sub(r'[^A-Za-z0-9.:-]', '', hp)[:32]} {n}" for hp, n in list(clusters.items())[:8]]
            tmp = OUT + ".new"
            with open(tmp, "w") as f: f.write("\n".join(lines) + "\n")
            os.replace(tmp, OUT); t_write = now + WRITE
        if select.select([s], [], [], 1.0)[0]:
            data, (ip, _) = s.recvfrom(128)
            ms = re.fullmatch(rb"MUSTAT (\S{1,40}) (\d{1,6}(?:\.\d{1,3})?) (\d{1,5}(?:\.\d{1,3})?)", data)
            if ms and (len(stats) < 64 or clean(ms.group(1).decode("ascii", "replace")) in stats):
                stats[clean(ms.group(1).decode("ascii", "replace"))] = (float(ms.group(2)), float(ms.group(3)))
            m = re.fullmatch(rb"MUTINY[12] (\S{1,40})(?: (\d{1,9}) (READY|BUSY) (\d{1,4}))?", data)
            if m and (ip in peers or len(peers) < 64) and clean(m.group(1).decode("ascii", "replace")) != me:
                up = int(m.group(2)) if m.group(2) else -1
                peers[ip] = (clean(m.group(1).decode("ascii", "replace")), time.monotonic(), up, (m.group(3) or b"?").decode(), int(m.group(4) or 0))

if __name__ == "__main__":
    sys.exit(main())
