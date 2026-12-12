#!/usr/bin/env python3
"""phonemes.py: P.H.O.N.E.M.E.S., mu-tiny's screen grid (Dan 12/02: "all system's phonehome for easy remote management").
Every mu node's beacon (usb/mu_lan.py, UDP 47474) is heard here; each node's screen is pulled from its view-only
:47475 and drawn as a grid straight onto this box's framebuffer (the NUC's monitor), no desktop, no browser, no decoding:
nodes send BGRX frames already shrunk to tile size by their own video engine, this side only copies bytes.
  Keys on this box's keyboard:  1-9 one node full screen (PASSTHRU)  G or 0 the grid  + / - passthru fps  Q quit
  B.I.G. B.O.T.H.E.R. (Dan 12/04): P every phone, S every streamer (both from A.N.D.O.C. on Tower and the NUC),
  TAB/SPACE next page, C cycle on/off (grid -> phones -> streamers every PHONEMES_CYCLE s, default 20), R reload this file
  Browser: http://<this box>:47480/  (the same grid as JPEGs, refreshed every 2 s)
Run as root inside the screen's tmux (it switches to an empty console, VT 8, in graphics mode so the text console can't
draw over it, and gives the screen back on exit):  python3 -I phonemes.py   [--no-fb] [--web PORT]
Stdlib only. A node running a benchmark answers BENCH and its tile says so (watching never skews the numbers)."""
import fcntl, json, math, os, re, select, signal, socket, struct, sys, termios, threading, time, tty, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BEACON, NODE_PORT = 47474, 47475
WEB = int(sys.argv[sys.argv.index("--web") + 1]) if "--web" in sys.argv else 47480
GONE = 20
ANDOC = os.environ.get("PHONEMES_ANDOC", "192.168.1.2:8830 192.168.1.3:8830").split()   # A.N.D.O.C. web on Tower + NUC
CYCLE = int(os.environ.get("PHONEMES_CYCLE", "20"))
PAGES = ("grid", "phones", "tvs")
nodes = {}            # ip -> [host, last heard]
lock = threading.Lock()
FONT = None

def clean(s): return re.sub(r"[^A-Z0-9.-]", "", s.upper())[:24] or "?"
def dname(s): return re.sub(r"[^A-Z0-9 .()+-]", "", s.upper()).strip()[:28] or "?"   # device names keep their spaces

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

# ---------- grandfather clock, glitch version, over the whole grid ----------
# Dan 12/03: "can the grandfather clock glitch still happen hourly over the 9 window grid from nuc's output hdmi screen?"
# Same strike as mu_tui.py (11/29): at :00 a µ-colour tear sweeps all 9 windows, then one 8-bit bong per hour
# (12-hour clock) from ~dtm/mu_bong.wav. Tiles and stats repaint themselves within a frame / 2 s afterwards.
# Test without waiting: touch /tmp/phonemes_strike (the next second strikes with the current hour).
STRIKE_NOW = "/tmp/phonemes_strike"
MU_COLS = (b"\xff\xe7\x6e\x00", b"\x29\xb4\xf0\x00", b"\xff\x7d\xc7\x00", WHITE, BLACK)   # cyan, gold, violet

def bongs(n):
    import subprocess
    # Dan 12/05 "no more on the hour dings. it's killing me": silent unless ~dtm/.mu_chime_on exists (the tear still runs)
    if not os.path.exists(os.path.expanduser("~dtm/.mu_chime_on")): return
    wav = os.path.expanduser("~dtm/mu_bong.wav")
    if not os.path.exists(wav): return
    for _ in range(n):
        for dev in ("default", "hdmi:0", "plughw:0,3"):
            try:
                if subprocess.run(["aplay", "-q", "-D", dev, wav], stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL, timeout=5).returncode == 0: break
            except Exception: pass
        time.sleep(0.15)

def strike(fb, n):
    import random
    rnd = random.Random()
    threading.Thread(target=bongs, args=(n,), daemon=True).start()
    for f in range(14):                       # ~1 s of tear frames across the full screen
        for _ in range(6 + f % 4):
            y = rnd.randrange(0, fb.h); h = rnd.choice((2, 4, 8, 16, 24)); x = rnd.randrange(0, fb.w // 3)
            fb.fill(x, min(y, fb.h - h), fb.w - x, h, rnd.choice(MU_COLS))
        time.sleep(0.07)
    fb.fill(0, 0, fb.w, fb.h, BLACK)           # clean slate; tiles and stats squares redraw on their own

def clock(fb):
    last = None
    while True:
        lt = time.localtime(); key = (lt.tm_yday, lt.tm_hour)
        now = os.path.exists(STRIKE_NOW)
        if now or (lt.tm_min == 0 and key != last):
            if now:
                try: os.remove(STRIKE_NOW)
                except OSError: pass
            else: last = key
            try: strike(fb, lt.tm_hour % 12 or 12)
            except Exception: pass
        time.sleep(1)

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
        self.fb.fill(self.x, self.y - 20, self.w, 20, GREY); s = self.host + ("  " + msg if msg else "")
        sc = 2 if len(s) * 16 <= self.w - 8 else 1   # narrow phone tiles: the small font fits twice the text
        self.fb.text(self.x + 4, self.y - 18 + (6 if sc == 1 else 0), s[: (self.w - 8) // (8 * sc)], AMBER if msg else WHITE, sc)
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
                msg = e.read(32).decode("ascii", "replace").strip() or str(e.code); self.label(msg); self.loading(msg, 10)
            except OSError:
                self.label("NO ANSWER"); self.loading("NO ANSWER", 5)
    def loading(self, why, secs):   # Dan 12/06: a busy or starting node shows a C64 tape-loading screen, not black
        base = loading_base(self.host, why, self.w, self.h); end = time.monotonic() + secs; k = 0
        while not self.stop and time.monotonic() < end:
            self.fb.blit(self.x, self.y, self.w, self.h, loading_frame(base, self.w, self.h, k)); k += 1; time.sleep(0.12)
    def sleep(self, s):
        end = time.monotonic() + s
        while not self.stop and time.monotonic() < end: time.sleep(0.2)

# ---------- B.I.G. B.O.T.H.E.R.: phones + streamers from A.N.D.O.C. (Dan 12/04) ----------
# Every A.N.D.O.C. host's /api/state, merged by device name (the copy that is on adb wins). A phone's screen is the host's
# /api/shot.raw (adb screencap fitted to the tile, BGRX, read-only); the phone being pulled shows its pull % in its label.
fleet = {"phones": [], "tvs": [], "pull": {}}

def get(u, t=6): return urllib.request.urlopen(u, timeout=t).read()

def andoc_poll():
    while True:
        rows = {"phones": {}, "tvs": {}}; pull = {}
        for h in ANDOC:
            try: d = json.loads(get(f"http://{h}/api/state"))
            except (OSError, ValueError): continue
            ip = h.split(":")[0]; who = "TOWER" if ip == "192.168.1.2" else "NUC" if ip == "192.168.1.3" else ip
            for key, src in (("phones", "phones"), ("tvs", "streamers")):
                for x in d.get(src) or []:
                    nm = dname(str(x.get("name") or x.get("id"))); on = x.get("state") == "device"
                    alts = (rows[key][nm][6] if nm in rows[key] else ()) + (((h, str(x.get("id")), who),) if on else ())
                    if nm not in rows[key] or (on and not rows[key][nm][3]): rows[key][nm] = (nm, str(x.get("id")), h, on, who, str(x.get("state")), alts)
                    else: rows[key][nm] = rows[key][nm][:6] + (alts,)
            a = d.get("active") or {}
            if a.get("state") == "pulling" and a.get("port"):
                try:
                    st = json.loads(get(f"http://{ip}:{int(a['port'])}/status.json", 4))
                    x = st.get("xfer") or {}; x = x if isinstance(x, dict) else {}
                    pull[str(a.get("serial"))] = "PULL %.0f%% %dM LEFT" % (float(st.get("pct") or 0), int(x.get("eta_s") or 0) // 60)
                except (OSError, ValueError, TypeError): pull[str(a.get("serial"))] = "PULLING"
        with lock:
            fleet["phones"] = sorted(rows["phones"].values(), key=lambda r: (not r[3], r[0]))[:9]
            fleet["tvs"] = sorted(rows["tvs"].values(), key=lambda r: (not r[3], r[0]))[:9]
            fleet["pull"] = pull
        time.sleep(5)

class AdbTile(Tile):   # one phone or streamer: a fitted screencap every ~2 s
    def __init__(self, fb, row, x, y, w, h):
        nm, did, host, on, who, state, alts = row; super().__init__(fb, None, nm, x, y, w, h, 0)
        self.alts = list(alts) or [(host, did, who)]; self.andoc, self.did, self.who = self.alts[0]
    def tag(self):
        with lock: p = fleet["pull"].get(self.did)
        return (p + "  " if p else "") + "@" + self.who
    def run(self):
        last = None
        while not self.stop:
            t = self.tag()
            if t != last: self.label(t); last = t
            try:
                b = get(f"http://{self.andoc}/api/shot.raw?" + urllib.parse.urlencode({"id": self.did, "w": self.w, "h": self.h}), 25)
                if len(b) == self.w * self.h * 4: self.fb.blit(self.x, self.y, self.w, self.h, b)
            except urllib.error.HTTPError as e:
                msg = e.read(40).decode("ascii", "replace")
                old = "not found" in msg and e.code == 404 and "adb" not in msg   # that A.N.D.O.C. predates /api/shot.raw
                if len(self.alts) > 1:   # the same device on the other host: rotate to it
                    self.alts.append(self.alts.pop(0)); self.andoc, self.did, self.who = self.alts[0]; last = None; continue
                self.label("UPDATE A.N.D.O.C." if old else (msg.strip()[:20] or str(e.code))); last = None
                self.sleep(15)
            except OSError: self.label("NO ANSWER"); last = None; self.sleep(5)
            self.sleep(2)

def layout_n(fb, n, aspect):   # n tiles of width/height = aspect, the column count that makes them biggest
    best = None; top0 = 30
    for cols in range(1, max(1, n) + 1):
        rows = -(-max(1, n) // cols); cw, ch = fb.w // cols, (fb.h - top0) // rows
        w = min(cw - 8, int((ch - 28) * aspect)) // 2 * 2; h = int(w / aspect) // 2 * 2
        if best is None or w * h > best[0]: best = (w * h, cols, rows, w, h)
    _, cols, rows, w, h = best; cw = fb.w // cols
    top = top0 + max(0, (fb.h - top0 - rows * (h + 28)) // 2)
    return [((i % cols) * cw + (cw - w) // 2, top + (i // cols) * (h + 28) + 24, w, h) for i in range(n)]

# ---------- the board: 9 fixed slots (Dan 12/03) ----------
# Screens where a mu node's beacon answers; Prometheus stats tiles (same C64 meter look as the DEK's PWNED page) for the
# machines with no shareable screen; FREE for future nodes. Not the M4RV. Unknown mu nodes fill the free slots.
# Row-major 3x3. The centre is the µ logo; MRGPU sits bottom right (Dan 12/03 "put mrgpu bottom right so the logo shows").
LOGO, FREE = "MU-TINY", "FREE"
# Dan 12/05: M4RV stats top left, the Acer's screen where the Asus screen was, the Asus once (bottom left, screen when
# its beacon answers, else its stats), the centre logo covered only while an alert is fresh.
SLOTS = [   # name, screen ip (mu node) or None, node-exporter instance, (gpu kind, gpu exporter instance)
    ("M4RV", None, "192.168.1.100:9100", ("m4rv", None)),
    ("ACER-CB-4G", "10.10.10.21", "10.10.10.21:9100", None),   # Dan 12/09: stats here when its screen is down
    ("NUC", None, "192.168.1.3:9100", ("igpu", "192.168.1.3:9836")),
    ("TOWER", None, "192.168.1.2:9100", ("nv", "192.168.1.2:9835")),
    (LOGO, None, None, None),
    ("ML350", None, None, None),   # Dan 12/09: HPE ML350 Gen10, no exporter yet; on a surge strip, no UPS
    ("ASUS GT 745M", "10.10.10.22", "10.10.10.22:9100", None),   # Dan 12/12: lab LAN behind mu-tiny-usg, DHCP-pinned
    ("APC", None, None, None),   # Dan 12/04: UPS + fleet watts in the free slot
    ("MRGPU", None, "192.168.1.5:9100", ("nv", "192.168.1.5:9835")),
]
SPECS = {"M4RV": "APPLE M4 10-CORE GPU", "NUC": "INTEL UHD 620", "TOWER": "QUADRO P2000 5GB",
         "ACER": "INTEL HD (BROADWELL)", "ASUS GT 745M": "GEFORCE GT 745M", "MRGPU": "RTX 4060 TI 16GB"}
ALERT_URL = os.environ.get("PHONEMES_ALERT", "http://192.168.1.100:8814/latest")   # µ alert relay on M4RV
ALERT_HOLD = int(os.environ.get("PHONEMES_ALERT_HOLD", "90"))   # seconds the centre shows an alert, then the logo again
PROM = os.environ.get("PROM", "http://192.168.1.2:9090")
stats = {}
# Dan 12/06 "new nodes take free square": a fixed square whose machine is down (Prometheus up == 0, no beacon) is free;
# a mu node heard on the LAN with no square of its own takes the next free one, with stats read straight from its
# node-exporter (<ip>:9100/metrics), since Prometheus only scrapes the fixed addresses.
upmap = {}     # fixed node-exporter instance -> 1/0, kept when Prometheus is unreachable so squares do not flap
direct = {}    # "<ip>:9100" -> stats dict for new nodes (same keys as stats)

def prom(q):
    u = PROM + "/api/v1/query?" + urllib.parse.urlencode({"query": q})
    return json.load(urllib.request.urlopen(u, timeout=5))["data"]["result"]

def poll():   # every 2 s, a handful of queries for all stats slots at once
    insts = [s[2] for s in SLOTS if s[2]]; rx = "|".join(insts)   # no re.escape: PromQL rejects "\." in a quoted string
    gmap = {s[3][1]: s[2] for s in SLOTS if s[3]}
    while True:
        d = {}
        try:
            for key, q in (("cpu", f'100*(1-avg by(instance)(rate(node_cpu_seconds_total{{mode="idle",instance=~"{rx}"}}[1m])))'),
                           ("load", f'node_load1{{instance=~"{rx}"}}'), ("avail", f'node_memory_MemAvailable_bytes{{instance=~"{rx}"}}'),
                           ("total", f'node_memory_MemTotal_bytes{{instance=~"{rx}"}}'), ("temp", f'max by(instance)(node_hwmon_temp_celsius{{instance=~"{rx}"}}) or max by(instance)(node_thermal_zone_temp{{instance=~"{rx}",type=~"x86_pkg_temp|B0D4"}})'),
                           ("watts", f'sum by(instance)(rate(node_rapl_package_joules_total{{instance=~"{rx}"}}[1m]))')):
                for r in prom(q): d.setdefault(r["metric"]["instance"], {})[key] = float(r["value"][1])
            for r in prom(f'100*(1-rate(node_cpu_seconds_total{{mode="idle",instance=~"{rx}"}}[1m]))'):
                d.setdefault(r["metric"]["instance"], {}).setdefault("cores", {})[int(r["metric"]["cpu"])] = float(r["value"][1])
            for q in ("100*nvidia_smi_utilization_gpu_ratio", "igpu_engines_render_3d_0_busy"):
                for r in prom(q):
                    n = gmap.get(r["metric"].get("instance"))
                    if n: d.setdefault(n, {})["gpu"] = float(r["value"][1])
            for r in prom("nvidia_smi_power_draw_watts"):
                n = gmap.get(r["metric"].get("instance"))
                if n: d.setdefault(n, {})["gwatts"] = float(r["value"][1])
            for r in prom("m4rv_combined_power_milliwatts"): d.setdefault("m4rv", {})["watts"] = float(r["value"][1]) / 1000
            m4 = d.setdefault("192.168.1.100:9100", {})   # M4RV slot: node-exporter + its powermetrics exporter
            for key, q, k in (("gpu", "m4rv_gpu_utilization_percent", 1), ("gwatts", "m4rv_gpu_power_milliwatts", 1000),
                              ("gmhz", "m4rv_gpu_frequency_mhz", 1), ("watts", "m4rv_combined_power_milliwatts", 1000),
                              ("temp", "m4rv_smc_temp_max_celsius", 1)):
                for r in prom(q): m4[key] = float(r["value"][1]) / k
            try:   # Dan 12/09 UPS strip: node label -> slot instance, fields under "ups"
                nl = {"tower": "192.168.1.2", "mrgpu": "192.168.1.5", "nuc": "192.168.1.3", "m4rv": "192.168.1.100"}
                nmap = {x[2].split(":")[0]: x[2] for x in SLOTS if x[2]}
                for key, q in (("chg", "ups_battery_charge_percent"), ("min", "ups_time_left_minutes"), ("bat", "ups_on_battery")):
                    for r in prom(q):
                        inst = nmap.get(nl.get(r["metric"].get("node")))
                        if inst: d.setdefault(inst, {}).setdefault("ups", {})[key] = float(r["value"][1])
            except (OSError, ValueError, KeyError): pass
            u = {r["metric"]["instance"]: int(float(r["value"][1])) for r in prom(f'up{{instance=~"{rx}"}}')}
            with lock: stats.clear(); stats.update(d); upmap.update(u)
        except (OSError, ValueError, KeyError):
            with lock: stats.clear()
        time.sleep(2)

def fixed_ips():
    return {ip for _, ip, _, _ in SLOTS if ip} | {i.split(":")[0] for _, _, i, _ in SLOTS if i}

def parse_metrics(txt):   # the few node-exporter lines a stats square needs -> {name: [(labels, value)]}
    want = ("node_cpu_seconds_total", "node_load1", "node_memory_MemAvailable_bytes", "node_memory_MemTotal_bytes",
            "node_hwmon_temp_celsius", "node_thermal_zone_temp", "node_rapl_package_joules_total")
    out = {}
    for ln in txt.splitlines():
        if not ln.startswith(want): continue
        m = re.match(r'([a-zA-Z_:]+)(\{[^}]*\})?\s+(\S+)', ln)
        if m:
            try: out.setdefault(m.group(1), []).append((dict(re.findall(r'(\w+)="([^"]*)"', m.group(2) or "")), float(m.group(3))))
            except ValueError: pass
    return out

def direct_poll():   # every 2 s: new nodes' stats straight from their node-exporter; CPU and watts as rates between reads
    prev = {}
    while True:
        fx = fixed_ips(); d = {}
        for ip, _ in alive():
            if ip in fx: continue
            inst = ip + ":9100"
            try: m = parse_metrics(get(f"http://{inst}/metrics", 3).decode("utf-8", "replace"))
            except OSError: continue
            now = time.monotonic(); st = {}; idle = {}; tot = {}
            for lb, v in m.get("node_cpu_seconds_total", []):
                c = int(lb.get("cpu", 0)); tot[c] = tot.get(c, 0) + v
                if lb.get("mode") == "idle": idle[c] = v
            j = sum(v for _, v in m.get("node_rapl_package_joules_total", []))
            p = prev.get(inst)
            if p and now > p[0]:
                cores = {}
                for c in tot:
                    dt = tot[c] - p[2].get(c, tot[c]); di = idle.get(c, 0) - p[1].get(c, idle.get(c, 0))
                    if dt > 0: cores[c] = max(0.0, min(100.0, 100 * (1 - di / dt)))
                if cores: st["cores"] = cores; st["cpu"] = sum(cores.values()) / len(cores)
                if j and p[3]: st["watts"] = max(0.0, (j - p[3]) / (now - p[0]))
            prev[inst] = (now, idle, tot, j)
            for key, name in (("load", "node_load1"), ("avail", "node_memory_MemAvailable_bytes"), ("total", "node_memory_MemTotal_bytes")):
                if m.get(name): st[key] = m[name][0][1]
            t = [v for _, v in m.get("node_hwmon_temp_celsius", [])] or [v for lb, v in m.get("node_thermal_zone_temp", []) if lb.get("type") in ("x86_pkg_temp", "B0D4")]
            if t: st["temp"] = max(t)
            d[inst] = st
        with lock: direct.clear(); direct.update(d)
        time.sleep(2)

C64 = {"bg": b"\x8d\x31\x40\x00", "border": b"\xc4\x69\x78\x00", "text": b"\xc4\x69\x78\x00", "white": WHITE, "dim": b"\x86\x6c\x6c\x00",
       "green": b"\x84\xd2\x9a\x00", "yellow": b"\x6f\xc7\xb8\x00", "red": b"\x59\x67\x9a\x00"}
def heat(v): return C64["green"] if v < 50 else C64["yellow"] if v < 80 else C64["red"]

class Canvas:   # a tile drawn in memory, then one blit
    def __init__(self, w, h, bg): self.w, self.h, self.b = w, h, bytearray(bg * (w * h))
    def rect(self, x, y, w, h, c):
        x0, x1 = max(0, x), min(self.w, x + w); row = c * max(0, x1 - x0)
        for j in range(max(0, y), min(self.h, y + h)): self.b[(j * self.w + x0) * 4:(j * self.w + x1) * 4] = row
    def text(self, x, y, s, c, sc):
        if not FONT: return
        for k, ch in enumerate(s.upper()):
            o = ord(ch); o = o if 32 <= o < 128 else 63; g = FONT[(o - 32) * 8:(o - 32) * 8 + 8]
            for j in range(8):
                for i in range(8):
                    if g[j] >> (7 - i) & 1: self.rect(x + (k * 8 + i) * sc, y + j * sc, sc, sc, c)
    def ring(self, cx, cy, r0, r1, v, t):
        fill = max(0, min(360, v * 3.6)) if v is not None else 0; run = int(t * 120) % int(max(fill, 6)) if v else -99
        for d in range(0, 360, 2):
            if d % 6 > 3: continue
            a = math.radians(d - 90); c, s = math.cos(a), math.sin(a)
            col = (C64["white"] if abs(d - run) < 4 else heat(v)) if (v is not None and d < fill) else C64["dim"] if v is None and (d + int(t * 90)) % 360 < 40 else C64["border"]
            for r in range(r0, r1 + 1):
                x, y = cx + int(c * r), cy + int(s * r)
                if 0 <= x < self.w and 0 <= y < self.h: self.b[(y * self.w + x) * 4:(y * self.w + x) * 4 + 4] = col

    def line(self, x0, y0, x1, y1, c, wd):
        n = max(abs(x1 - x0), abs(y1 - y0), 1)
        for i in range(n + 1):
            x, y = x0 + (x1 - x0) * i // n, y0 + (y1 - y0) * i // n; self.rect(x - wd // 2, y - wd // 2, wd, wd, c)
    def speedo(self, cx, cy, r, v, sc):   # Dan 12/05: the dial as an old C64 racing-game speedometer
        a0, span = 225, 270                # 0 % at lower left, 100 % at lower right, clockwise over the top
        for k in range(0, 101, 2):         # chunky block arc: 2 % steps, red zone from 80 %
            a = math.radians(a0 - span * k / 100); big = k % 10 == 0
            col = (C64["red"] if k >= 80 else C64["yellow"] if k >= 60 else C64["green"]) if (v is not None and k <= v) else C64["border"]
            r0 = r - (r // 4 if big else r // 7)
            for rr in range(r0, r + 1, max(1, sc)):
                self.rect(cx + int(math.cos(a) * rr), cy - int(math.sin(a) * rr), sc + 1, sc + 1, col)
        for k in (0, 50, 100):
            a = math.radians(a0 - span * k / 100); t = str(k)
            rr = r * 3 // 4 if k != 50 else r // 2   # 0 / 100 out by the arc ends, clear of the readout
            self.text(cx + int(math.cos(a) * rr) - len(t) * 4 * sc, cy - int(math.sin(a) * rr) - 4 * sc, t, C64["dim"], sc)
        if v is not None:                  # the needle, with a little wobble like a cartridge-era dash
            a = math.radians(a0 - span * max(0, min(100, v + math.sin(time.monotonic() * 9) * 0.8)) / 100)
            self.line(cx, cy, cx + int(math.cos(a) * (r - r // 6)), cy - int(math.sin(a) * (r - r // 6)), C64["white"], max(2, sc + 1))
        self.rect(cx - 3 * sc, cy - 3 * sc, 6 * sc, 6 * sc, C64["text"])
        t = ("%03.0f" % v) if v is not None else "---"
        self.text(cx - len(t) * 8 * (sc + 1) // 2, cy + 6 * sc, t, heat(v) if v is not None else C64["dim"], sc + 1)

def stats_canvas(name, inst, w, h):
    cv = Canvas(w, h, C64["bg"]); sc = max(1, h // 150); st = stats.get(inst) or direct.get(inst)
    cv.rect(0, 0, w, 3, C64["border"]); cv.rect(0, h - 3, w, 3, C64["border"]); cv.rect(0, 0, 3, h, C64["border"]); cv.rect(w - 3, 0, 3, h, C64["border"])
    cv.text(10, 10, name, C64["white"], sc + 1)
    if not st:
        cv.text(10, 10 + 20 * sc, "NO EXPORTER YET" if name == "ML350" else "NO DATA", C64["dim"], sc)
        if name == "ML350": cv.text(10, h - 11, "SURGE ONLY", C64["dim"], 1)
        return cv
    y = 14 + 18 * sc; lh = 11 * sc
    cv.text(10, y, "CPU %3.0f%%  LOAD %.1f" % (st.get("cpu", 0), st.get("load", 0)), heat(st.get("cpu", 0)), sc); y += lh
    if "total" in st: cv.text(10, y, "RAM %.1f/%.0f GB" % ((st["total"] - st.get("avail", 0)) / 1e9, st["total"] / 1e9), C64["text"], sc); y += lh
    if "temp" in st: cv.text(10, y, "TEMP %.0fC" % st["temp"], heat(st["temp"]), sc); y += lh
    if "watts" in st: cv.text(10, y, "PWR %.1fW" % st["watts"], heat(st["watts"] * 4), sc); y += lh   # 25 W reads red
    if "gwatts" in st: cv.text(10, y, "GPU PWR %.0fW" % st["gwatts"], heat(st["gwatts"] / 1.6), sc); y += lh   # 160 W reads red
    g = st.get("gpu"); cv.text(10, y, ("GPU %3.0f%%" % g) if g is not None else "GPU NO DATA", heat(g) if g is not None else C64["dim"], sc)
    if "gmhz" in st: y += lh; cv.text(10, y, "GPU %4.0f MHZ" % st["gmhz"], C64["text"], sc)
    r1 = min(h * 2 // 5, w // 5); cx, cy = w - r1 - 14, 12 + r1
    cv.speedo(cx, cy, r1, g, sc)
    spec = SPECS.get(name, "")[: max(4, (w - 20) // (8 * sc))]   # right-aligned inside the tile
    cv.text(w - 10 - len(spec) * 8 * sc, cy + r1 - 4 * sc, spec, C64["dim"], sc)
    cores = st.get("cores", {}); n = len(cores)
    if n:
        bh = max(10, h // 6); by = h - bh - 10; bw = max(2, (w - 20) // n)
        for k, cpu in enumerate(sorted(cores)):
            v = cores[cpu]; x = 10 + k * bw; cv.rect(x, by, bw - 1, bh, C64["border"]); hh = int(bh * max(0, min(100, v)) / 100); cv.rect(x, by + bh - hh, bw - 1, hh, heat(v))
        cv.text(10, by - 10 * sc, "%d CORES" % n, C64["dim"], sc)
    u = st.get("ups")   # UPS strip: charge, runtime, red when on battery / under 5 min / under 30 %
    if u and "chg" in u:
        onb = u.get("bat", 0) >= 1; low = onb or u.get("min", 99) < 5 or u["chg"] < 30
        t = ("BAT %.0f%%" % u["chg"]) + ((" %.0fM" % u["min"]) if "min" in u else "") + (" ON BATTERY!" if onb else "")
        cv.text(10, h - 11, t, C64["red"] if low else C64["green"], 1)
    elif name == "ML350": cv.text(10, h - 11, "SURGE ONLY", C64["dim"], 1)
    return cv

class StatsTile(Tile):
    def __init__(self, fb, name, inst, x, y, w, h): super().__init__(fb, None, name, x, y, w, h, 0); self.inst = inst
    def run(self):
        self.label("STATS")
        while not self.stop:
            cv = stats_canvas(self.host, self.inst, self.w, self.h); self.fb.blit(self.x, self.y, self.w, self.h, bytes(cv.b)); self.sleep(2)

class FreeTile(Tile):
    def run(self):
        cv = Canvas(self.w, self.h, BLACK); cv.rect(0, 0, self.w, 2, GREY); cv.rect(0, self.h - 2, self.w, 2, GREY); cv.rect(0, 0, 2, self.h, GREY); cv.rect(self.w - 2, 0, 2, self.h, GREY)
        m = "FREE SLOT" if self.host.startswith("SLOT ") else "NOT ON ADB" if "@" in self.host else "OFFLINE"
        cv.text(max(2, self.w // 2 - len(m) * 8), self.h // 2 - 8, m, GREY, 2); b = bytes(cv.b)
        while not self.stop:   # redraw: the hourly strike blanks the whole screen (12/04 µ logo went missing)
            self.label("FREE" if self.host.startswith("SLOT ") else ""); self.fb.blit(self.x, self.y, self.w, self.h, b); self.sleep(5)

APC_NIS = os.environ.get("PHONEMES_APC", "192.168.1.2:3551")
def apc_status():   # apcupsd NIS: 2-byte length + "status", replies are length-prefixed "KEY : value" lines until a 0 length
    h, pt = APC_NIS.rsplit(":", 1); out = {}
    with socket.create_connection((h, int(pt)), timeout=4) as c:
        c.sendall(struct.pack(">H", 6) + b"status"); f = c.makefile("rb")
        while True:
            hd = f.read(2)
            if len(hd) < 2: break
            n = struct.unpack(">H", hd)[0]
            if not n: break
            k, _, v = f.read(n).decode("ascii", "replace").partition(":"); out[k.strip()] = v.strip()
    return out

def num(v):
    m = re.match(r"[-0-9.]+", v or ""); return float(m.group()) if m else None

def apc_canvas(w, h):
    cv = Canvas(w, h, C64["bg"]); sc = max(1, h // 150)
    cv.rect(0, 0, w, 3, C64["border"]); cv.rect(0, h - 3, w, 3, C64["border"]); cv.rect(0, 0, 3, h, C64["border"]); cv.rect(w - 3, 0, 3, h, C64["border"])
    cv.text(10, 10, "POWER", C64["white"], sc + 1); y = 14 + 18 * sc; lh = 11 * sc
    try: a = apc_status()
    except OSError: a = {}
    if a:
        pct, nom = num(a.get("LOADPCT")), num(a.get("NOMPOWER")); st = a.get("STATUS", "?")
        cv.text(10, y, "UPS " + st[:12], C64["green"] if st.startswith("ONLINE") else C64["red"], sc); y += lh
        if pct is not None and nom: cv.text(10, y, "LOAD %.0fW (%.0f%%)" % (pct * nom / 100, pct), heat(pct), sc); y += lh
        b, t = num(a.get("BCHARGE")), num(a.get("TIMELEFT"))
        if b is not None: cv.text(10, y, "BATT %.0f%%  %.1f MIN" % (b, t or 0), heat(100 - b) if b < 100 else C64["green"], sc); y += lh
        v = num(a.get("LINEV"))
        if v: cv.text(10, y, "LINE %.0fV" % v, C64["text"], sc); y += lh
    else: cv.text(10, y, "UPS NO DATA", C64["dim"], sc); y += lh
    with lock: s = {k: dict(v) for k, v in stats.items()}
    names = {i: n for n, _, i, _ in SLOTS if i}; tot = 0.0
    for inst, st in sorted(s.items()):
        wt = st.get("gwatts", 0) + st.get("watts", 0)
        if not wt: continue
        tot += wt; nm = "M4RV" if inst == "m4rv" else names.get(inst, inst)
        cv.text(10, y, "%-6s %.0fW" % (nm[:6], wt), C64["text"], sc); y += lh
    cv.text(10, y, "METERED %.0fW" % tot, C64["yellow"], sc)
    cv.text(10, h - 14 * sc, "GPU+CPU PKG ONLY", C64["dim"], sc)
    return cv

class ApcTile(Tile):
    def run(self):
        self.label("UPS")
        while not self.stop:
            cv = apc_canvas(self.w, self.h); self.fb.blit(self.x, self.y, self.w, self.h, bytes(cv.b)); self.sleep(5)

# ---------- NODE STARTING: C64 tape-loading screen for busy / not-yet-answering screen squares (Dan 12/06) ----------
C64PAL = [b"\x00\x00\x00\x00", b"\xff\xff\xff\x00", b"\x2b\x37\x68\x00", b"\xb2\xa4\x70\x00", b"\x86\x3d\x6f\x00",
          b"\x43\x8d\x58\x00", b"\x79\x28\x35\x00", b"\x6f\xc7\xb8\x00", b"\x25\x4f\x6f\x00", b"\x00\x39\x43\x00",
          b"\x59\x67\x9a\x00", b"\x44\x44\x44\x00", b"\x6c\x6c\x6c\x00", b"\x84\xd2\x9a\x00", b"\xb5\x5e\x6c\x00", b"\x95\x95\x95\x00"]
_logo_small = {}
def logo_small(w, h):   # the µ cube logo at a third of the square's size (nearest neighbour from mu_logo_WxH.bgra), or None
    if (w, h) not in _logo_small:
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"mu_logo_{w}x{h}.bgra"); out = None
        try:
            b = open(p, "rb").read()
            if len(b) == w * h * 4:
                sw, sh = w // 3, h // 3; o = bytearray(sw * sh * 4)
                for j in range(sh):
                    src = b[(3 * j * w) * 4:(3 * j * w + w) * 4]; row = bytearray(sw * 4)
                    for c in range(4): row[c::4] = src[c::12][:sw]
                    o[j * sw * 4:(j + 1) * sw * 4] = row
                out = (sw, sh, bytes(o))
        except OSError: pass
        _logo_small[(w, h)] = out
    return _logo_small[(w, h)]

def loading_base(host, why, w, h):   # the still part: C64 blue box, LOAD line, µ cube, NODE STARTING
    cv = Canvas(w, h, C64["border"]); bx, by = w // 10, h // 9; iw, ih = w - 2 * bx, h - 2 * by
    cv.rect(bx, by, iw, ih, C64["bg"]); sc = max(1, h // 300) + (1 if w >= 500 else 0)
    cv.text(bx + 8, by + 6, ('LOAD"%s",8,1' % host)[: (iw - 16) // (8 * sc)], C64["text"], sc)
    cv.text(bx + 8, by + 6 + 10 * sc, "SEARCHING", C64["text"], sc)
    lg = logo_small(w, h)
    if lg:
        sw, sh, b = lg; lx, ly = (w - sw) // 2, by + 6 + 22 * sc
        if ly + sh < by + ih - 22 * sc:
            for j in range(sh): cv.b[((ly + j) * w + lx) * 4:((ly + j) * w + lx + sw) * 4] = b[j * sw * 4:(j + 1) * sw * 4]
    t = "NODE STARTING"; ts = sc + 1 if len(t) * 8 * (sc + 1) < iw - 16 else sc
    cv.text((w - len(t) * 8 * ts) // 2, by + ih - 10 * ts - 12 * sc, t, C64["white"], ts)
    cv.text(bx + 8, by + ih - 10 * sc, ("%s   READY." % why)[: (iw - 16) // (8 * sc)], C64["dim"], sc)
    return cv

def loading_frame(base, w, h, k):   # tape-loading raster stripes in the border, new pattern every frame
    b = bytearray(base.b); bx, by = w // 10, h // 9; rnd = (k * 2654435761) & 0xffffffff; y = 0
    while y < h:
        rnd = (rnd * 1103515245 + 12345) & 0x7fffffff; th = 2 + rnd % 7; col = C64PAL[(rnd >> 8) % 16]
        for j in range(y, min(h, y + th)):
            if by <= j < h - by:   # beside the box: left and right margins only
                b[j * w * 4:(j * w + bx) * 4] = col * bx; b[(j * w + w - bx) * 4:(j + 1) * w * 4] = col * bx
            else: b[j * w * 4:(j + 1) * w * 4] = col * w
        y += th
    return bytes(b)

class LogoTile(Tile):   # the µ cube: mu_logo_WxH.bgra beside this file (mu_splash_build.py renders 572x320 and 1920x1080)
    def run(self):
        p = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"mu_logo_{self.w}x{self.h}.bgra")
        try: b = open(p, "rb").read()
        except OSError: b = b""
        if len(b) != self.w * self.h * 4:
            cv = Canvas(self.w, self.h, BLACK); cv.text(self.w // 2 - 56, self.h // 2 - 8, LOGO, AMBER, 2); b = bytes(cv.b)
        while not self.stop:   # redraw: the hourly strike blanks the whole screen (12/04 µ logo went missing)
            al = alert_now()
            if al: self.label("ALERT"); self.fb.blit(self.x, self.y, self.w, self.h, bytes(alert_canvas(al, self.w, self.h).b))
            else: self.label(); self.fb.blit(self.x, self.y, self.w, self.h, b)
            self.sleep(3)

def alert_now():   # the newest µ alert if it is younger than ALERT_HOLD, else None (relay down = logo)
    try: a = json.load(urllib.request.urlopen(ALERT_URL, timeout=2))
    except (OSError, ValueError): return None
    return a if a.get("ts") and time.time() - a["ts"] < ALERT_HOLD else None

def alert_canvas(a, w, h):
    lv = a.get("level", "warn"); col = C64["red"] if lv in ("crit", "ring") else C64["yellow"] if lv == "warn" else C64["green"]
    cv = Canvas(w, h, C64["bg"]); sc = max(1, h // 150); bd = 4 + 2 * (int(time.monotonic() * 2) % 2)   # border blinks
    cv.rect(0, 0, w, bd, col); cv.rect(0, h - bd, w, bd, col); cv.rect(0, 0, bd, h, col); cv.rect(w - bd, 0, bd, h, col)
    cv.text(14, 14, "ALERT  " + a.get("kind", "").upper(), col, sc + 1)
    words, lines, cur = a.get("head", "").upper().split(), [], ""
    per = max(8, (w - 28) // (8 * (sc + 1)))
    for wd in words:
        if len(cur) + len(wd) + 1 > per: lines.append(cur); cur = wd
        else: cur = (cur + " " + wd).strip()
    lines.append(cur)
    for i, ln in enumerate(lines[:4]): cv.text(14, 14 + (14 + i * 12) * (sc + 1) // 1, ln, C64["white"], sc + 1)
    cv.text(14, h - 14 - 8 * sc, time.strftime("%H:%M:%S", time.localtime(a["ts"])) + "  (%d S AGO)" % (time.time() - a["ts"]), C64["dim"], sc)
    return cv

def board():   # [(kind, name, ip or instance)] x 9
    al = dict(alive()); out = []; used = set()
    for name, ip, inst, _ in SLOTS:
        if name == LOGO: out.append(("logo", LOGO, None))
        elif name == FREE: out.append(("free", "SLOT %d" % (len(out) + 1), None))
        elif name == "APC": out.append(("apc", "APC POWER", None))
        elif ip:
            down = ip not in al and (not inst or upmap.get(inst) == 0)
            out.append(("off", name, ip) if down else ("screen", al.get(ip, name), ip) if ip in al else ("stats", name, inst) if inst else ("off", name, ip)); used.add(ip)
        else: out.append(("off", name, inst) if upmap.get(inst) == 0 and inst.split(":")[0] not in al else ("stats", name, inst))
        if inst: used.add(inst.split(":")[0])
    extra = [("stats", host, ip + ":9100") for ip, host in alive() if ip not in used]   # new mu nodes, by beacon
    for want in ("free", "off"):   # new nodes take FREE squares first, then squares whose own machine is down
        for i, k in enumerate(out):
            if k[0] == want and extra: out[i] = extra.pop(0)
    while len(out) < 9: out.append(("free", "SLOT %d" % (len(out) + 1), None))
    return out[:9]

def layout(fb, n=9):   # 3x3 of 16:9 tiles with a 20 px label bar each, centred
    cols = 3; rows = 3; cw, ch = fb.w // cols, (fb.h - 30) // rows
    w = min(cw - 8, (ch - 28) * 16 // 9) // 2 * 2; h = (w * 9 // 16) // 2 * 2
    top = 30 + max(0, (fb.h - 30 - rows * (h + 28)) // 2)
    return [((i % cols) * cw + (cw - w) // 2, top + (i // cols) * (h + 28) + 24, w, h) for i in range(n)]

def main_fb():
    global FONT
    fb = FB(); tfd, undo = console_take()
    def bye(*_): undo(); os._exit(0)
    signal.signal(signal.SIGTERM, bye); signal.signal(signal.SIGHUP, bye)
    threading.Thread(target=poll, daemon=True).start()
    threading.Thread(target=direct_poll, daemon=True).start()
    threading.Thread(target=clock, args=(fb,), daemon=True).start()
    threading.Thread(target=andoc_poll, daemon=True).start()
    mode = os.environ.get("PHONEMES_PAGE", "grid"); mode = mode if mode in PAGES else "grid"   # phones = A.N.D.O.C. first
    pfps, tiles, shown = 5, [], None
    cycle, flip = CYCLE > 0 and os.environ.get("PHONEMES_HOLD") != "1", time.monotonic() + CYCLE
    try:
        while True:
            if FONT is None:
                for ip, _ in alive():
                    try: FONT = urllib.request.urlopen(f"http://{ip}:{NODE_PORT}/font", timeout=3).read(768); break
                    except OSError: pass
            if cycle and mode in PAGES and time.monotonic() >= flip:
                mode = PAGES[(PAGES.index(mode) + 1) % len(PAGES)]; flip = time.monotonic() + CYCLE
            with lock: fl = {"phones": list(fleet["phones"]), "tvs": list(fleet["tvs"])}
            bd = board() if mode not in ("phones", "tvs") else [r[:5] for r in fl[mode]]
            want = (mode, tuple(bd), pfps, FONT is not None)
            if want != shown:
                for t in tiles: t.stop = True
                for t in tiles: t.join(timeout=3)
                fb.fill(0, 0, fb.w, fb.h, BLACK); tiles = []
                cyc = f"  CYCLE {CYCLE}S" if cycle and mode in PAGES else ""
                if mode in ("phones", "tvs"):
                    rows = fl[mode]; on = sum(1 for r in rows if r[3])
                    fb.text(8, 6, ("B.I.G. B.O.T.H.E.R.  PHONES" if mode == "phones" else "B.I.G. B.O.T.H.E.R.  STREAMERS") + f" {on} OF {len(rows)} ON ADB{cyc}   G GRID P PHONES S TVS TAB NEXT C CYCLE Q QUIT", BLUE)
                else:
                    live = sum(1 for k in bd if k[0] in ("screen", "stats"))
                    fb.text(8, 6, "P.H.O.N.E.M.E.S.  " + (f"PASSTHRU {pfps} FPS" if mode != "grid" else f"{live} OF 9 UP{cyc}") + "   1-9 SLOT G GRID P PHONES S TVS TAB NEXT C CYCLE Q QUIT", BLUE)
                def make(kind, name, ref, x, y, w, h, fps):
                    if kind == "screen": return Tile(fb, ref, name, x, y, w, h, fps)
                    if kind == "stats": return StatsTile(fb, name, ref, x, y, w, h)
                    if kind == "logo": return LogoTile(fb, None, name, x, y, w, h, 0)
                    if kind == "apc": return ApcTile(fb, None, name, x, y, w, h, 0)
                    t = FreeTile(fb, None, name + ("  OFFLINE" if kind == "off" else ""), x, y, w, h, 0); return t
                if mode in ("phones", "tvs"):
                    rows = fl[mode]
                    if not rows: fb.text(fb.w // 2 - 200, fb.h // 2, "NO A.N.D.O.C. ANSWER YET", GREY, 3)
                    for r, (x, y, w, h) in zip(rows, layout_n(fb, len(rows), 9 / 19.5 if mode == "phones" else 16 / 9)):
                        tiles.append(AdbTile(fb, r, x, y, w, h) if r[3] else FreeTile(fb, None, r[0] + "  " + r[5].upper() + " @" + r[4], x, y, w, h, 0))
                elif mode == "grid":
                    for (kind, name, ref), (x, y, w, h) in zip(bd, layout(fb)): tiles.append(make(kind, name, ref, x, y, w, h, 1))
                else:
                    kind, name, ref = bd[int(mode) - 1]
                    w = min(fb.w, (fb.h - 54) * 16 // 9) // 2 * 2; h = (w * 9 // 16) // 2 * 2
                    tiles.append(make(kind, name, ref, (fb.w - w) // 2, 54, w, h, pfps))
                for t in tiles: t.start()
                shown = want
            if tfd is not None and select.select([tfd], [], [], 1.0)[0]:
                k = os.read(tfd, 8).decode("ascii", "ignore").lower()
                if "q" in k: break
                if "r" in k:   # reload this file (new code without the Q-Q-respawn dance)
                    for t in tiles: t.stop = True
                    undo(); os.execv(sys.executable, [sys.executable] + sys.orig_argv[1:] if hasattr(sys, "orig_argv") else [sys.executable, "-I"] + sys.argv)
                if "g" in k or "0" in k: mode = "grid"
                if "p" in k: mode = "phones"
                if "s" in k: mode = "tvs"
                if "\t" in k or " " in k: mode = PAGES[(PAGES.index(mode) + 1) % len(PAGES)] if mode in PAGES else "grid"
                if "c" in k: cycle = not cycle
                if k.strip("+=-") != "" or "\t" in k or " " in k: flip = time.monotonic() + max(CYCLE, 60)   # a key press holds the page a minute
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
