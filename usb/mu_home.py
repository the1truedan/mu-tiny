#!/usr/bin/env python3
# mu_home.py: the compute home screen, first thing a mu-tiny node shows after boot (Dan 12/11: "the starter image is just 'what can
# this system do, what is needed, and here it is on the network for orchestration'"; "pure black background with the cube µ and
# clear text indicators of the compute capabilities and ram/cpu/gpu/local storage or ssd"). ENTER or SPACE opens the DEK (games, FSR).
# Black panel, the µ cube on top, then: this PC, address + uptime + READY/BUSY, CPU, RAM, GPU + compute APIs with GFLOPS, video engine,
# local disks (SSD/HDD/USB), CAN (measured on this node), NEEDS (what it lacks), and the FLEET race board (mu nodes heard on the LAN,
# ranked by GFLOPS, with tok/s where their compute report is on this stick).
# Data: reports/<host>.caps.json (mu_caps.py, job "caps"), /tmp/mu_lan.txt (mu_lan.py beacon), /proc, /sys. Missing data = shown as "-".
# Cost: draws to /dev/fb0 only when a line changes (uptime: once a minute), sleeps in select() on the keyboards otherwise.
# Steps aside: never draws while /run/mu-hold exists (jobs show mu_busy.py there); exits when the DEK, a game or the text menu runs.
import glob, json, os, re, select, struct, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
REPORTS = os.path.join(HERE, "reports")
CYAN, WHITE, GREEN, AMBER, DIM = (bytes(c) for c in ((200, 190, 90, 0), (225, 225, 225, 0), (90, 220, 120, 0), (60, 170, 240, 0), (120, 120, 120, 0)))


def rd(p, d=""):
    try: return open(p).read().strip()
    except OSError: return d


def fmt_up(s):
    if s is None or s < 0: return "?"
    if s < 3600: return f"{s // 60}M"
    if s < 86400: return f"{s // 3600}H{s % 3600 // 60:02d}"
    return f"{min(99, s // 86400)}D{s % 86400 // 3600:02d}H"


def num(rx, txt):
    m = re.search(rx, txt or "")
    return float(m.group(1)) if m else None


def caps_for(host):
    try: return json.load(open(os.path.join(REPORTS, host + ".caps.json")))
    except (OSError, ValueError): return {}


def best(c):
    """(best GFLOPS of any engine, best LLM generate tok/s) from a caps report."""
    g = [v for v in ((c.get("gpu_math") or {}).get("gles2_gflops"), (c.get("gpu_math") or {}).get("opencl_gflops"), (c.get("gpu_math") or {}).get("glcompute_gflops")) if v]
    meas = c.get("measured") or {}
    for k, v in meas.items():
        for l in (v if isinstance(v, list) else [v]):
            if "GFLOPS" in str(l) and k != "llm":
                sz = [float(v) for v in re.findall(r"\b\d+:([\d.]+)", str(l).split("GFLOPS", 1)[1])]   # numpy: "cores 8 GFLOPS 1024:73.6 2048:89.0"
                x = max(sz) if sz else num(r"([\d.]+) GFLOPS", str(l)); x and g.append(x)   # (12/12: read the core count as GFLOPS)
    t = [num(r"generate ([\d.]+) tok/s", str(l)) for l in meas.get("llm", []) if "decisions" in str(l)]
    t = [x for x in t if x]
    return (max(g) if g else None), (max(t) if t else None)


# Boot screen LLM status (Dan 12/12): last known best generate tok/s from this node's caps report, CPU and GPU apart, and
# whether the GPU "driver bypass" worked (llama.cpp on Mesa Vulkan, no vendor driver).
ICON_OK, ICON_FAIL, ICON_CPU, ICON_WAIT = "\u26a1", "\u274c", "\U0001f9e0", "\u23f3"
ICON_TXT = {ICON_OK: "[GPU OK]", ICON_FAIL: "[GPU FAIL]", ICON_CPU: "[CPU]", ICON_WAIT: "[NOT RUN]"}


def llm_status(c):
    """(cpu tok/s, gpu tok/s, gpu device, icon) from a caps report; None where not measured."""
    meas = c.get("measured") or {}
    cpu = [num(r"generate ([\d.]+) tok/s", str(l)) for l in meas.get("llm", []) if " vulkan " not in str(l)]
    cpu += [num(r"generate ([\d.]+) tok/s", str(l)) for l in meas.get("llmvk", []) if re.match(r"LLMVK \S+ cpu:", str(l))]
    gpu, dev, failed = [], None, False
    for l in meas.get("llmvk", []):
        x = re.match(r"LLMVK \S+ (.+?): pp512 [\d.]+ tok/s, generate ([\d.]+) tok/s", str(l))
        if x and x.group(1) != "cpu" and float(x.group(2)) > 0:
            if not gpu or float(x.group(2)) > max(gpu): dev = x.group(1)
            gpu.append(float(x.group(2)))
        elif re.match(r"LLMVK \S+ (?!cpu).+ failed", str(l)): failed = True
    cpu = [x for x in cpu if x]; ct, gt = (max(cpu) if cpu else None), (max(gpu) if gpu else None)
    icon = ICON_OK if gt else ICON_FAIL if failed else ICON_CPU if ct else ICON_WAIT
    return ct, gt, dev, icon


def tok_cell(c, fallback=None):
    """Fleet board cell: icon, CPU best, GPU best."""
    ct, gt, _, icon = llm_status(c)
    ct = ct or fallback
    if not ct and not gt: return f"{ICON_WAIT} - tok/s"
    return f"{icon} {ct:g}" + (f" / GPU {gt:g}" if gt else "") + " tok/s"


def short_gpu(n):
    n = re.sub(r"\s*\[[0-9a-f]{4}:[0-9a-f]{4}\].*$", "", n); n = re.sub(r"\(rev \w+\)", "", n)
    for a, b in (("Intel Corporation ", "INTEL "), ("Advanced Micro Devices, Inc. ", "AMD "), ("[AMD/ATI] ", ""), ("NVIDIA Corporation ", "NVIDIA "),
                 ("Core Processor Integrated Graphics Controller", "IRONLAKE HD"), ("Integrated Graphics Controller", "IGPU")):
        n = n.replace(a, b)
    return n.strip()


def disks():
    boot = ""
    for l in rd("/proc/mounts").splitlines():
        p = l.split()
        if len(p) > 1 and p[1] in ("/media/mudata", "/media/usb", "/"):
            boot = boot or re.sub(r"^/dev/|p?\d+$", "", p[0])
    out = []
    for b in sorted(glob.glob("/sys/block/*")):
        n = os.path.basename(b)
        if re.match(r"(loop|ram|zram|sr|fd|dm-|md)", n) or "boot" in n: continue
        gb = int(rd(f"{b}/size", "0") or 0) * 512 / 1e9
        if gb < 1: continue
        dev = os.path.realpath(f"{b}/device"); usb = "/usb" in dev
        kind = "USB" if usb else "NVME SSD" if n.startswith("nvme") else "EMMC" if n.startswith("mmc") else ("HDD" if rd(f"{b}/queue/rotational") == "1" else "SSD")
        size = f"{gb:.0f}G" if gb >= 10 else f"{gb:.1f}G"
        out.append((usb, f"{n.upper()} {size} {kind}{' (THIS STICK)' if n == boot else ''}"))
    loc = [s for u, s in out if not u]
    return [s for u, s in out], bool(loc)


def lan():
    me, peers, stats = {}, [], {}
    for l in rd("/tmp/mu_lan.txt").splitlines():
        p = l.split()
        if p[:1] == ["S"] and len(p) == 4:
            try: stats[p[1]] = (float(p[2]) or None, float(p[3]) or None)
            except ValueError: pass
        elif p[:1] == ["M"] and len(p) >= 3: me = {"up": int(p[1]), "st": p[2]}
        elif p[:1] == ["P"] and len(p) >= 4:
            peers.append({"host": p[1], "ip": p[2], "age": int(p[3]), "up": int(p[4]) if len(p) > 4 else -1, "st": p[5] if len(p) > 5 else "?",
                          "ram": p[6] if len(p) > 6 else "?"})
    return me, peers, stats


def my_ip():
    try:
        for l in subprocess.run(["ip", "-4", "-o", "addr", "show", "scope", "global"], capture_output=True, text=True, timeout=3).stdout.splitlines():
            m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", l)
            if m: return m.group(1)
    except (OSError, subprocess.SubprocessError): pass
    return "NO NETWORK"


def lines():
    host = os.uname().nodename; c = caps_for(host)
    pc = " ".join(x for x in (rd("/sys/class/dmi/id/sys_vendor"), rd("/sys/class/dmi/id/product_name")) if x and "o.e.m" not in x.lower()) or host
    me, peers, stats = lan(); up = int(float(rd("/proc/uptime", "0 0").split()[0]))
    st = me.get("st") or ("BUSY" if os.path.exists("/run/mu-hold") else "READY")
    L = [(pc.upper(), CYAN), (f"{host}  {my_ip()}  UP {fmt_up(up)}  {st} FOR JOBS", GREEN if st == "READY" else AMBER), ("", DIM)]
    cpu = c.get("cpu") or {}
    model = cpu.get("model") or next((l.split(":", 1)[1].strip() for l in rd("/proc/cpuinfo").splitlines() if l.startswith("model name")), "-")
    model = re.sub(r"\((R|TM)\)|CPU|Processor|@", " ", model); model = re.sub(r"\s+", " ", model).strip()
    flags = " ".join(f.upper().replace("_", ".") for f in cpu.get("flags", [])) or "-"
    L.append((f"CPU   {model}, {cpu.get('threads') or os.cpu_count()} THREADS, {flags}", WHITE))
    mt = {l.split(":")[0]: int(l.split()[1]) for l in rd("/proc/meminfo").splitlines() if l.split()[1:2] and l.split()[1].isdigit()}
    tot = mt.get("MemTotal", 0) // 1024; free = (c.get("ram") or {}).get("available_mb") or mt.get("MemAvailable", 0) // 1024
    L.append((f"RAM   {tot / 1024:.1f} GB, {free / 1024:.1f} GB FREE FOR JOBS", WHITE))
    gm = c.get("gpu_math") or {}; vk = c.get("vulkan") or []
    for g in (c.get("gpus") or [])[:2]:
        L.append((f"GPU   {short_gpu(g.get('name', '-'))}", WHITE))
    api = [f"VULKAN {(vk[0].get('driver') or vk[0].get('device') or 'YES').split('(')[0].strip()}" if vk else "VULKAN NONE",
           f"GLES2 {gm['gles2_gflops']:g} GFLOPS" if gm.get("gles2_gflops") else "GLES2 -",
           f"OPENCL {gm['opencl_gflops']:g} GFLOPS" if gm.get("opencl_gflops") else "OPENCL NONE",
           f"MATMUL {gm['glcompute_gflops']:g} GFLOPS" if gm.get("glcompute_gflops") else "MATMUL -"]
    if os.path.exists(os.path.join(HERE, "ext/gles2/fsr1_gles2.py")) and not vk: api.append("FSR1 ON GLES2")
    L.append(("      " + " | ".join(api), WHITE))
    ct, gt, gdev, icon = llm_status(c)
    if ct or gt or icon == ICON_FAIL:
        L.append((f"LLM   {icon} BEST " + (f"CPU {ct:g} TOK/S" if ct else "CPU -") + (f" | VULKAN {gt:g} TOK/S ON {short_gpu(gdev).upper()}, NO VENDOR DRIVER" if gt
                  else " | GPU BYPASS FAILED" if icon == ICON_FAIL else " | NO GPU RESULT YET"), GREEN if gt else WHITE))
    else: L.append((f"LLM   {ICON_WAIT} NO TOK/S YET: RUN  sh mu_job.sh ai  THEN  caps", AMBER))
    ve = c.get("video_engine") or {}
    if ve: L.append((f"VIDEO DECODE {', '.join(ve.get('decode') or ['NONE'])} | ENCODE {', '.join(ve.get('encode') or ['NONE'])}", WHITE))
    dl, local = disks()
    L.append(("DISK  " + (" | ".join(dl) if dl else "-") + ("" if local else " | NO LOCAL DISK"), WHITE))
    L.append(("", DIM))
    if not c:
        L.append(("CAN   NOT MEASURED YET: RUN  sh mu_job.sh gamut  (OR caps)", AMBER))
    seen = {}
    for t in [t for t in c.get("tools", []) if t.get("status") == "measured"]:   # same result for several tools -> one line
        seen.setdefault(t.get("why", "").split(";")[0], []).append(t["tool"])
    for why, tools in list(seen.items())[:5]:
        L.append((f"CAN   {' / '.join(tools)}: {why}", GREEN))
    for t in [t for t in c.get("tools", []) if t.get("status") == "no"][:3]:
        L.append((f"NEEDS {t['tool']}: {t.get('why', '')}", AMBER))
    # FLEET race board: this node + every mu node heard, ranked by best GFLOPS (stats only where its caps report is on this stick)
    g, tk = best(c)
    board = [(g or 0, host, "THIS NODE", st, g, tok_cell(c, tk))]
    for p in peers:
        pc_ = caps_for(p["host"]); pg, pt = best(pc_)
        if pg is None and pt is None: pg, pt = stats.get(p["host"], (None, None))   # MUSTAT beacon from that node
        board.append((pg or 0, p["host"], f"UP {fmt_up(p['up'] + 0 if p['up'] >= 0 else -1)}", p["st"] if p["age"] <= 10 else "GONE", pg, tok_cell(pc_, pt)))
    nready = sum(1 for b in board if b[3] == "READY")
    L.append(("", DIM)); L.append((f"FLEET {len(board)} MU NODES, {nready} READY  (RANKED BY GFLOPS)", CYAN))
    for i, (_, h, u, s, bg, bt) in enumerate(sorted(board, key=lambda b: -b[0])[:5]):
        L.append((f"{i + 1}.\t{h[:24]}\t{u}\t{s}\t{f'{bg:g} GFLOPS' if bg else '- GFLOPS'}\t{bt}",
                  GREEN if s == "READY" else DIM, (0, 30, 330, 450, 540, 700)))
    L.append(("", DIM)); L.append(("ENTER = DEK: GAMES + FSR\tAll ur moth-balled units belong to µs", DIM, (0, 330)))
    out = []   # label column (Dan 12/11 low-vision font): "CPU   value" -> label, tab, value
    for item in L:
        m = re.match(r"^(CPU|RAM|GPU|LLM|VIDEO|DISK|CAN|NEEDS)?\s+(?=\S)", item[0]) if len(item) == 2 else None
        out.append((f"{m.group(1) or ''}\t{item[0][m.end():]}", item[1], (0, 92)) if m else item)
    return out


def fb():
    try:
        W, H = (int(v) for v in rd("/sys/class/graphics/fb0/virtual_size").split(","))
        return W, H, int(rd("/sys/class/graphics/fb0/stride")), int(rd("/sys/class/graphics/fb0/bits_per_pixel"))
    except ValueError:
        return None


def base(W, H, S):
    """Black frame with the µ cube centred in the top part. Returns (frame, first text row)."""
    frame = bytearray(S * H)
    try:
        src = open(f"{HERE}/mu_cube.fb", "rb").read(); SW = 1376
        x0, y0, x1, y1 = 474, 62, 890, 570                   # cube + M.U.T.I.N.Y. title box in mu_cube.fb (as mu_busy.py)
        cw, ch = x1 - x0, y1 - y0
        k = max(1, -(-ch // max(1, int(H * 0.24))))          # integer downscale to about a quarter of the panel height
        ow, oh = cw // k, ch // k; ox, oy = (W - ow) // 2, 8
        for y in range(oh):
            sy = y0 + y * k; srow = src[sy * SW * 4:(sy + 1) * SW * 4]
            row = srow[x0 * 4:(x0 + ow) * 4] if k == 1 else b"".join(srow[(x0 + x * k) * 4:(x0 + x * k) * 4 + 4] for x in range(ow))
            row = bytes(0 if i % 4 != 3 and v < 24 else v for i, v in enumerate(row))
            o = (oy + y) * S + ox * 4; frame[o:o + len(row)] = row
        return frame, oy + oh + 10
    except (OSError, ValueError):
        return frame, 16


class Atlas:
    """fonts/<name>.bin + .json: 8-bit coverage per glyph (cell = advance), made on the Mac from Atkinson Hyperlegible Bold 20 px
    (low-vision font, Braille Institute, SIL OFL; Dan 12/11). Each glyph is blended onto black once per colour, then drawn as row copies."""
    def __init__(s, base):
        m = json.load(open(base + ".json", encoding="utf-8")); s.blob = open(base + ".bin", "rb").read(); s.h, s.g, s.c = m["h"], m["glyphs"], {}
        s.ic = {}   # colour status icons (Noto Emoji, Apache-2.0; tools/mu_emoji_atlas.py), BGRX tiles at the same row height
        try:
            e = os.path.join(os.path.dirname(base), f"emoji_{s.h}"); em = json.load(open(e + ".json", encoding="utf-8")); eb = open(e + ".bin", "rb").read()
            for ch, (off, w) in em["icons"].items():
                s.ic[ch] = ([eb[off + y * w * 4:off + (y + 1) * w * 4] if any(eb[off + y * w * 4:off + (y + 1) * w * 4]) else None for y in range(s.h)], w)
        except (OSError, ValueError, KeyError): pass   # no icon file: icons fall back to their text tags (ICON_TXT)

    def glyph(s, ch, col):
        if ch in s.ic: return s.ic[ch]
        if ch in ICON_TXT: ch = "?"
        k = (ch, col)
        if k not in s.c:
            off, w, adv = s.g.get(ch) or s.g["?"]; rows = []
            for y in range(s.h):
                a = s.blob[off + y * w:off + (y + 1) * w]
                rows.append(bytes(v for p in a for v in (col[0] * p // 255, col[1] * p // 255, col[2] * p // 255, 0)) if any(a) else None)
            s.c[k] = (rows, adv)
        return s.c[k]


def draw_atlas(frame, W, S, top, L, A, rowh):
    frame[top * S:] = bytes(len(frame) - top * S); Hf = len(frame) // S; x0 = 24
    for n, item in enumerate(L):
        text, col = item[0], item[1]; tabs = item[2] if len(item) > 2 else (0,); ty = top + n * rowh
        if ty + A.h > Hf: break
        for k, seg in enumerate(text.split("\t")):
            x = x0 + tabs[min(k, len(tabs) - 1)] + (0 if k < len(tabs) else 12 * (k - len(tabs) + 1))
            for ch in seg:
                rows, adv = A.glyph(ch, col)
                if x + adv > W - 8: break
                for y, r in enumerate(rows):
                    if r: o = (ty + y) * S + x * 4; frame[o:o + len(r)] = r
                x += adv


def draw(frame, W, S, top, L, font, rowh):   # fallback: the kit's 8x8 font, 2x, upper case
    frame[top * S:] = bytes(len(frame) - top * S)
    maxc = W // 16 - 2; x0 = 16
    for n, item in enumerate(L):
        text, col = item[0].replace("\t", "  ").replace("µ", "MU"), item[1]
        for ic, tag in ICON_TXT.items(): text = text.replace(ic, tag)
        ty = top + n * rowh
        if ty + 16 > len(frame) // S: break
        for i, ch in enumerate(text.upper()[:maxc]):
            g = ord(ch) - 32
            if not 0 < g < 96: continue
            for r in range(8):
                bits = font[g * 8 + r]
                if not bits: continue
                for b in range(8):
                    if bits << b & 128:
                        o = (ty + r * 2) * S + (x0 + i * 16 + b * 2) * 4
                        frame[o:o + 8] = col * 2; frame[o + S:o + S + 8] = col * 2


def others_running():
    for p in os.listdir("/proc"):
        if not p.isdigit() or int(p) == os.getpid(): continue
        try: cl = open(f"/proc/{p}/cmdline", "rb").read()
        except OSError: continue
        if b"fsrvk" in cl or b"mu_menu.py" in cl or b"glplay.py" in cl: return True
    return False


def keyboards(fds=None):
    """{fd: path} of every keyboard; with fds, opens only the ones not yet held (a reattached keyboard comes back)."""
    fds = {} if fds is None else fds; have = set(fds.values())
    for ln in rd("/proc/bus/input/devices").splitlines():
        if ln.startswith("H: Handlers=") and "kbd" in ln:
            for x in ln.split("=", 1)[1].split():
                d = f"/dev/input/{x}"
                if x.startswith("event") and d not in have:
                    try: fds[os.open(d, os.O_RDONLY | os.O_NONBLOCK)] = d
                    except OSError: pass
    return fds


def main():
    if "--text" in sys.argv:                                  # print the screen as text (ssh check, no fb)
        for t in lines(): print(t[0].replace("\t", "  "))
        return
    f = fb()
    if not f or f[3] != 32: sys.exit("mu_home: no 32 bpp framebuffer")
    W, H, S, _ = f; frame0, top = base(W, H, S)
    try: A = Atlas(f"{HERE}/fonts/atkinson_bold_20"); rowh = A.h + 2
    except (OSError, ValueError, KeyError): A = None; font = open(f"{HERE}/fsr/font8x8.bin", "rb").read(); rowh = 19 if H >= 760 else 17
    kb = keyboards(); EV = struct.Struct("llHHi"); last = None; t_last = 0
    open("/tmp/mu_home.pid", "w").write(str(os.getpid()))
    while True:
        if others_running(): return
        now = time.time()
        if now - t_last >= 10:
            t_last = now; keyboards(kb)
            if not os.path.exists("/run/mu-hold"):
                L = lines()
                if L != last:
                    frame = bytearray(frame0)
                    draw_atlas(frame, W, S, top, L, A, rowh) if A else draw(frame, W, S, top, L, font, rowh)
                    try:
                        with open("/dev/tty1", "w") as t: t.write("\033[?25l")
                    except OSError: pass
                    try:
                        with open("/dev/fb0", "wb") as o: o.write(frame)
                    except OSError: pass
                    last = L
            else:
                last = None                                   # redraw fully once the job's busy screen goes away
        r = select.select(list(kb), [], [], 10)[0] if kb else (time.sleep(10) or [])
        for fd in r:
            try: data = os.read(fd, EV.size * 32)
            except BlockingIOError: continue
            except OSError: data = b""
            if not data:   # keyboard unplugged (iLO console closed, 12/12): a dead fd stays "ready" and spun a core; drop it
                os.close(fd); kb.pop(fd, None); continue
            for i in range(0, len(data) - EV.size + 1, EV.size):
                _, _, ty, code, val = EV.unpack_from(data, i)
                if ty == 1 and val == 1 and code in (28, 57, 96):   # ENTER, SPACE, keypad ENTER: open the DEK
                    subprocess.Popen(["sh", f"{HERE}/mu_dek.sh"], env=dict(os.environ, DEK_BOOT="1"), cwd=HERE, start_new_session=True,
                                     stdin=subprocess.DEVNULL, stdout=open("/tmp/mu_dek.out", "w"), stderr=subprocess.STDOUT)
                    return


if __name__ == "__main__":
    main()
