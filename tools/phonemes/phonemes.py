#!/usr/bin/env python3
"""phonemes.py: P.H.O.N.E.M.E.S., mu-tiny's screen grid (Dan 12/02: "all system's phonehome for easy remote management").
Every mu node's beacon (usb/mu_lan.py, UDP 47474) is heard here; each node's screen is pulled from its view-only
:47475 and drawn as a grid straight onto this box's framebuffer (the NUC's monitor), no desktop, no browser, no decoding:
nodes send BGRX frames already shrunk to tile size by their own video engine, this side only copies bytes.
  Keys on this box's keyboard:  1-9 one node full screen (PASSTHRU)  G or 0 the grid  + / - passthru fps  Q quit
  Browser: http://<this box>:47480/  (the same grid as JPEGs, refreshed every 2 s)
Run as root inside the screen's tmux (it switches to an empty console, VT 8, in graphics mode so the text console can't
draw over it, and gives the screen back on exit):  python3 -I phonemes.py   [--no-fb] [--web PORT]
Stdlib only. A node running a benchmark answers BENCH and its tile says so (watching never skews the numbers)."""
import fcntl, json, math, os, re, select, signal, socket, struct, sys, termios, threading, time, tty, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BEACON, NODE_PORT = 47474, 47475
WEB = int(sys.argv[sys.argv.index("--web") + 1]) if "--web" in sys.argv else 47480
GONE = 20
nodes = {}            # ip -> [host, last heard]
lock = threading.Lock()
FONT = None

def clean(s): return re.sub(r"[^A-Z0-9.-]", "", s.upper())[:24] or "?"

def listen():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"): s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    s.bind(("", BEACON))
    while True:
        data, (ip, _) = s.recvfrom(64)
        m = re.fullmatch(rb"MUTINY1 (\S{1,40})", data)
        if m:
            with lock:
                if ip in nodes or len(nodes) < 32: nodes[ip] = [clean(m.group(1).decode("ascii", "replace")), time.monotonic()]

def alive():
    now = time.monotonic()
    with lock: return sorted(((ip, h) for ip, (h, t) in nodes.items() if now - t < GONE), key=lambda x: x[1])[:9]

# ---------- framebuffer ----------
class FB:
    def __init__(self, dev="/dev/fb0"):
        g = "/sys/class/graphics/fb0/"
        self.w, self.h = map(int, open(g + "virtual_size").read().split(","))
        self.stride = int(open(g + "stride").read()); self.f = os.open(dev, os.O_RDWR)
    def blit(self, x, y, w, h, buf):          # buf = w*h*4 BGRX
        rw = w * 4
        for j in range(h):
            if 0 <= y + j < self.h: os.pwrite(self.f, buf[j * rw:(j + 1) * rw], (y + j) * self.stride + x * 4)
    def fill(self, x, y, w, h, bgrx):
        row = bgrx * w
        for j in range(h): os.pwrite(self.f, row, (y + j) * self.stride + x * 4)
    def text(self, x, y, s, col, scale=2, bg=b"\x00\x00\x00\x00"):
        if not FONT: return
        w = len(s) * 8 * scale; h = 8 * scale; buf = bytearray(bg * (w * h))
        for k, ch in enumerate(s.upper()):
            c = ord(ch); c = c if 32 <= c < 128 else 63; g = FONT[(c - 32) * 8:(c - 32) * 8 + 8]
            for j in range(8):
                for i in range(8):
                    if g[j] >> (7 - i) & 1:
                        for yy in range(scale):
                            o = ((j * scale + yy) * w + (k * 8 + i) * scale) * 4; buf[o:o + 4 * scale] = col * scale
        self.blit(x, y, w, h, bytes(buf))

BLACK, GREY, WHITE = b"\x00\x00\x00\x00", b"\x40\x40\x40\x00", b"\xff\xff\xff\x00"
AMBER, BLUE = b"\x00\xc0\xff\x00", b"\xc4\x69\x78\x00"   # C64 light blue-ish (BGRX)

def console_take():   # VT 8 in graphics mode: the text console stops drawing; returns an undo
    VT_ACTIVATE, VT_WAITACTIVE, KDSETMODE = 0x5606, 0x5607, 0x4B3A
    try:
        t = os.open("/dev/tty8", os.O_RDWR)
        c = os.open("/dev/tty0", os.O_RDWR); fcntl.ioctl(c, VT_ACTIVATE, 8); fcntl.ioctl(c, VT_WAITACTIVE, 8)
        fcntl.ioctl(t, KDSETMODE, 1)
        old = termios.tcgetattr(t); tty.setraw(t)
    except OSError as e:
        print("console: no VT switch (" + str(e) + "), drawing over the console"); return None, lambda: None
    def undo():
        try: termios.tcsetattr(t, termios.TCSANOW, old); fcntl.ioctl(t, KDSETMODE, 0); fcntl.ioctl(c, VT_ACTIVATE, 1)
        except OSError: pass
    return t, undo

# ---------- tiles ----------
class Tile(threading.Thread):
    """Streams one node at w x h and blits each frame at (x, y). Stops when .stop is set or the layout changes."""
    def __init__(self, fb, ip, host, x, y, w, h, fps):
        super().__init__(daemon=True); self.fb, self.ip, self.host, self.x, self.y, self.w, self.h, self.fps = fb, ip, host, x, y, w, h, fps
        self.stop = False
    def label(self, msg=""):
        self.fb.fill(self.x, self.y - 20, self.w, 20, GREY)
        self.fb.text(self.x + 4, self.y - 18, (self.host + ("  " + msg if msg else ""))[: self.w // 16], AMBER if msg else WHITE)
    def run(self):
        while not self.stop:
            self.label()
            try:
                r = urllib.request.urlopen(f"http://{self.ip}:{NODE_PORT}/stream.raw?w={self.w}&h={self.h}&fps={self.fps}", timeout=10)
                n = self.w * self.h * 4
                while not self.stop:
                    b = r.read(n)
                    if len(b) < n: break
                    self.fb.blit(self.x, self.y, self.w, self.h, b)
                r.close()
            except urllib.error.HTTPError as e:
                msg = e.read(32).decode("ascii", "replace").strip() or str(e.code); self.label(msg)
                self.fb.fill(self.x, self.y, self.w, self.h, BLACK); self.sleep(10)
            except OSError:
                self.label("NO ANSWER"); self.sleep(5)
    def sleep(self, s):
        end = time.monotonic() + s
        while not self.stop and time.monotonic() < end: time.sleep(0.2)

def layout(fb, n):   # grid of 16:9 tiles with a 20 px label bar each, centred
    cols = 1 if n <= 1 else 2 if n <= 4 else 3; rows = max(1, math.ceil(n / cols))
    cw, ch = fb.w // cols, (fb.h - 30) // rows
    w = min(cw - 8, (ch - 28) * 16 // 9) // 2 * 2; h = (w * 9 // 16) // 2 * 2
    top = 30 + max(0, (fb.h - 30 - rows * (h + 28)) // 2)   # centred vertically
    out = []
    for i in range(n):
        c, r = i % cols, i // cols
        out.append((c * cw + (cw - w) // 2, top + r * (h + 28) + 24, w, h))
    return out

def main_fb():
    global FONT
    fb = FB(); tfd, undo = console_take()
    def bye(*_): undo(); os._exit(0)
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGHUP, bye)
    mode, pfps, tiles, shown = "grid", 5, [], None
    try:
        while True:
            if FONT is None:
                for ip, _ in alive():
                    try: FONT = urllib.request.urlopen(f"http://{ip}:{NODE_PORT}/font", timeout=3).read(768); break
                    except OSError: pass
            al = alive(); want = (mode, tuple(al), pfps, FONT is not None)
            if want != shown:
                for t in tiles: t.stop = True
                for t in tiles: t.join(timeout=3)
                fb.fill(0, 0, fb.w, fb.h, BLACK); tiles = []
                title = "P.H.O.N.E.M.E.S.  " + (f"PASSTHRU {pfps} FPS" if mode != "grid" else f"{len(al)} NODES") + "   1-9 NODE  G GRID  +/- FPS  Q QUIT"
                fb.text(8, 6, title, BLUE)
                if mode == "grid":
                    if not al: fb.text(8, 60, "NO NODES HEARD YET (BEACON UDP 47474)", WHITE)
                    for (ip, host), (x, y, w, h) in zip(al, layout(fb, len(al))): tiles.append(Tile(fb, ip, host, x, y, w, h, 1))
                else:
                    k = int(mode) - 1
                    if k < len(al):
                        w = min(fb.w, (fb.h - 54) * 16 // 9) // 2 * 2; h = (w * 9 // 16) // 2 * 2
                        tiles.append(Tile(fb, al[k][0], al[k][1], (fb.w - w) // 2, 54, w, h, pfps))
                    else: fb.text(8, 60, f"NO NODE {k + 1}", WHITE)
                for t in tiles: t.start()
                shown = want
            if tfd is not None and select.select([tfd], [], [], 1.0)[0]:
                k = os.read(tfd, 8).decode("ascii", "ignore").lower()
                if "q" in k: break
                if "g" in k or "0" in k: mode = "grid"
                for d in "123456789":
                    if d in k: mode = d
                if "+" in k or "=" in k: pfps = min(15, pfps + 1)
                if "-" in k: pfps = max(1, pfps - 1)
            elif tfd is None: time.sleep(1)
    finally:
        for t in tiles: t.stop = True
        undo()

# ---------- browser grid ----------
PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>P.H.O.N.E.M.E.S.</title><style>body{margin:0;background:#111;color:#ddd;font:14px monospace}
h1{font-size:16px;margin:8px 12px;color:#7869c4}#g{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:10px;padding:10px}
figure{margin:0}figcaption{background:#333;padding:3px 6px}img{width:100%;aspect-ratio:16/9;background:#000;display:block}</style>
<h1>P.H.O.N.E.M.E.S. <span id=n></span></h1><div id=g></div><script>
async function tick(){const r=await fetch('/nodes.json');const L=await r.json();document.getElementById('n').textContent=L.length+' nodes';
const g=document.getElementById('g');const t=Date.now();
g.innerHTML=L.map(([ip,h])=>`<figure><figcaption>${h.replace(/[^A-Z0-9.-]/g,'')} ${ip.replace(/[^0-9.]/g,'')}</figcaption>
<a href="http://${ip}:47475/shot.png?w=1920&h=1080" target=_blank><img src="http://${ip}:47475/shot.jpg?w=640&h=360&t=${t}" alt="no frame"></a></figure>`).join('');}
tick();setInterval(tick,2000)</script>"""

class Web(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        b, ct = (json.dumps(alive()).encode(), "application/json") if self.path == "/nodes.json" else (PAGE.encode(), "text/html")
        self.send_response(200); self.send_header("Content-Type", ct); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

if __name__ == "__main__":
    threading.Thread(target=listen, daemon=True).start()
    threading.Thread(target=lambda: ThreadingHTTPServer(("", WEB), Web).serve_forever(), daemon=True).start()
    if "--no-fb" in sys.argv:
        while True: time.sleep(3600)
    main_fb()
