#!/usr/bin/env python3
# mu_intro.py: M.U.T.I.N.Y. boot intro, an old-school C64-scene style crack intro drawn straight to /dev/fb0 (Dan 11/30).
#   1  READY. / LOAD"µ",8,1 typed, loader stripes in the border
#   2  the hand-written CD-R spins (rainbow sheen in the 16-colour palette, "µ-tiny" in sharpie, "proprietary drivers"
#      crossed out), loading bar fills under it
#   3  the disc tilts toward a slot and slides in, light pours out of the slot
#   4  the µ cube appears (spinning wireframe), "µ-TINY" under it, copper bars, sine scroller with the PWNED line
# Music: an original 3-voice SID-style tune (pulse bass, 50 Hz arpeggio, lead with vibrato, noise drums), synthesised
# with numpy and played through ALSA (aplay). Nothing is sampled or copied from any real demo or tune.
# Only numpy and the Terminus console font are needed (both in the kit). Runs ~22 s, then gives tty1 back.
#   doas python3 mu_intro.py [--result "PWNED +NVIDIA"] [--png DIR (write frames, no fb)] [--mute] [--seconds N]
import math, os, struct, sys, time, gzip, zlib, subprocess, wave
import numpy as np

A = sys.argv[1:]
def opt(k, d=None):
    return A[A.index(k) + 1] if k in A and A.index(k) + 1 < len(A) else d
RESULT = opt("--result", "PWNED"); PNG = opt("--png"); MUTE = "--mute" in A or PNG; SECS = float(opt("--seconds", 22))
W, H = 384, 216; SX, SY, SW, SH = 32, 8, 320, 200          # inner 320x200 screen inside the border
FPS = 25

# 16-colour C64-like palette (the commonly used "Pepto" measurements)
PAL = np.array([(0, 0, 0), (255, 255, 255), (136, 57, 50), (103, 182, 189), (139, 63, 150), (85, 160, 73), (64, 49, 141),
                (191, 206, 114), (139, 84, 41), (87, 66, 0), (184, 105, 98), (80, 80, 80), (120, 120, 120), (148, 224, 137),
                (120, 105, 196), (159, 159, 159)], np.uint8)
BLK, WHT, RED, CYN, PUR, GRN, BLU, YEL, ORG, BRN, LRED, DGRY, GRY, LGRN, LBLU, LGRY = range(16)

# ---------------- font: Terminus 8x16 bold, packed to 8x8 by OR-ing row pairs (chunky, C64-ish)
def load_font():
    for f in ("/usr/share/consolefonts/ter-v16b.psf.gz", "/usr/share/consolefonts/ter-v16n.psf.gz"):
        if os.path.exists(f):
            b = gzip.open(f).read(); break
    else:
        here = os.path.dirname(os.path.abspath(__file__)); f = os.path.join(here, "ter-v16b.psf.gz")
        b = gzip.open(f).read()
    g = {}
    if b[:2] == b"\x36\x04":                                  # PSF1 (Alpine's Terminus): 8 px wide, uint16 unicode table
        mode, h = b[2], b[3]; n = 512 if mode & 1 else 256; hs = 4
        glyphs = [b[hs + i * h: hs + (i + 1) * h] for i in range(n)]
        def bits1(gl):
            a = np.unpackbits(np.frombuffer(gl, np.uint8)).reshape(h, 8).astype(bool)
            return a[0::2] | a[1::2] if h == 16 else a[:8]
        if mode & 6:
            u = np.frombuffer(b[hs + n * h:], "<u2"); i = 0; seq = False
            for v in u:
                if v == 0xFFFF: i += 1; seq = False
                elif v == 0xFFFE: seq = True
                elif not seq and i < n: g.setdefault(chr(v), bits1(glyphs[i]))
        else:
            for i in range(256): g[chr(i)] = bits1(glyphs[i])
        return g
    magic, ver, hs, flags, n, cs, h, w = struct.unpack("<8I", b[:32]); assert magic == 0x864AB572
    rowb = (w + 7) // 8
    glyphs = [b[hs + i * cs: hs + (i + 1) * cs] for i in range(n)]
    def bits(gl):
        a = np.unpackbits(np.frombuffer(gl, np.uint8)).reshape(h, rowb * 8)[:, :8].astype(bool)
        return a[0::2] | a[1::2] if h == 16 else a[:8]
    if flags & 1:
        p = hs + n * cs; i = 0
        while i < n and p < len(b):
            e = b.index(b"\xff", p); seq = b[p:e].split(b"\xfe")[0]
            for ch in seq.decode("utf-8", "ignore"):
                g.setdefault(ch, bits(glyphs[i]))
            p = e + 1; i += 1
    else:
        for i in range(min(n, 256)): g[chr(i)] = bits(glyphs[i])
    return g
FONT = load_font()
def glyph(c):
    return FONT.get(c, FONT.get(c.upper(), FONT.get("?")))

def text_mask(s, scale=1):
    m = np.zeros((8, 8 * len(s)), bool)
    for i, c in enumerate(s): m[:, i * 8:(i + 1) * 8] = glyph(c)
    return np.kron(m, np.ones((scale, scale), bool)) if scale > 1 else m

def put(img, mask, x, y, col):
    h, w = mask.shape; x0, y0 = max(x, 0), max(y, 0); x1, y1 = min(x + w, W), min(y + h, H)
    if x1 <= x0 or y1 <= y0: return
    sub = mask[y0 - y:y1 - y, x0 - x:x1 - x]
    if np.ndim(col) == 0: img[y0:y1, x0:x1][sub] = col
    else:
        c = np.broadcast_to(np.asarray(col, np.uint8)[y0 - y:y1 - y, None], sub.shape); img[y0:y1, x0:x1][sub] = c[sub]

# ---------------- the CD-R: label bitmap in disc coordinates (radius R), drawn once, sampled rotated each frame
R = 66
def make_label():
    S = 2 * R; lab = np.full((S, S), 255, np.uint8)       # 255 = no ink
    put_l = lambda m, x, y, c: lab.__setitem__((slice(y, y + m.shape[0]), slice(x, x + m.shape[1])),
                                                np.where(m, c, lab[y:y + m.shape[0], x:x + m.shape[1]]))
    m = text_mask("µ-tiny", 2); put_l(m, R - m.shape[1] // 2, R + 14, BLK)          # big sharpie, below the hub
    for k, (s, y) in enumerate((("proprietary", R - 44), ("drivers", R - 34))):
        m = text_mask(s); x = R - m.shape[1] // 2; put_l(m, x, y, BLU)
        lab[y + 4:y + 5, x - 2:x + m.shape[1] + 2] = RED                              # crossed out in red
    m = text_mask("v0.1"); put_l(m, R + 26, R + 4, RED)
    return lab
LABEL = make_label()
yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
SHEEN = np.array([LGRY, WHT, LGRY, GRY, LGRY, CYN, LBLU, PUR, LRED, YEL, LGRN, LGRY, WHT, LGRY, GRY, LGRY], np.uint8)

def draw_disc(img, cx, cy, ang, tilt=0.0, clip_y=None, scale=1.0):
    sy = max(math.cos(tilt), 0.08)
    dx = (xx - cx) / scale; dy = (yy - cy) / (sy * scale); r = np.sqrt(dx * dx + dy * dy)
    on = r < R
    if clip_y is not None: on &= yy < clip_y
    th = np.arctan2(dy, dx)
    data = on & (r >= 24); hub = on & (r < 24) & (r >= 9)
    sh = SHEEN[(((th * 2 - ang * 0.6) / (2 * math.pi) * 16 + r / 22).astype(int)) % 16]
    img[data] = sh[data]; img[hub] = LGRY; img[on & (r >= 22) & (r < 24)] = GRY; img[on & (r >= R - 1.5)] = GRY
    c, s = math.cos(-ang), math.sin(-ang)                  # label rotates with the disc
    lx = (dx * c - dy * s + R).astype(int); ly = (dx * s + dy * c + R).astype(int)
    ok = on & (lx >= 0) & (lx < 2 * R) & (ly >= 0) & (ly < 2 * R)
    ink = np.full(img.shape, 255, np.uint8); ink[ok] = LABEL[ly[ok], lx[ok]]
    m = ink != 255; img[m] = ink[m]

# ---------------- lines for the cube
def line(img, x0, y0, x1, y1, col, th=1):
    n = int(max(abs(x1 - x0), abs(y1 - y0))) + 1
    xs = np.linspace(x0, x1, n).astype(int); ys = np.linspace(y0, y1, n).astype(int)
    for ox in range(th):
        for oy in range(th):
            a = xs + ox; b = ys + oy; k = (a >= 0) & (a < W) & (b >= 0) & (b < H); img[b[k], a[k]] = col
CUBE = np.array([(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], np.float32)
EDGES = [(a, b) for a in range(8) for b in range(a + 1, 8) if bin(a ^ b).count("1") == 1]
def draw_cube(img, cx, cy, size, t, col):
    ax, ay = t * 0.9, t * 1.3
    rx = np.array([[1, 0, 0], [0, math.cos(ax), -math.sin(ax)], [0, math.sin(ax), math.cos(ax)]])
    ry = np.array([[math.cos(ay), 0, math.sin(ay)], [0, 1, 0], [-math.sin(ay), 0, math.cos(ay)]])
    p = CUBE @ rx.T @ ry.T; z = p[:, 2] + 4; px = cx + p[:, 0] * size * 4 / z; py = cy + p[:, 1] * size * 4 / z
    for a, b in EDGES: line(img, px[a], py[a], px[b], py[b], col, 2)
    m = text_mask("µ", 3); put(img, m, int(cx - m.shape[1] / 2), int(cy - m.shape[0] / 2), CYN)

# ---------------- music: original tune, SID-ish voices
def tune(path, secs):
    sr = 22050; bpm = 125; step = 60 / bpm / 4; n = int(secs * sr); t = np.arange(n) / sr; out = np.zeros(n, np.float32)
    f = lambda m: 440 * 2 ** ((m - 69) / 12)
    chords = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]            # Am F C G
    lead = [76, 0, 81, 0, 84, 0, 83, 81, 81, 0, 84, 0, 89, 0, 88, 84, 79, 0, 76, 0, 79, 0, 84, 0, 83, 0, 86, 0, 79, 0, 83, 86]
    def pulse(fr, duty, tt): return np.where((tt * fr) % 1 < duty, 1.0, -1.0)
    steps = int(secs / step)
    for i in range(steps):
        a = int(i * step * sr); b = min(int((i + 1) * step * sr), n); tt = t[a:b] - t[a]; env = np.exp(-tt * 6)
        bar = (i // 16) % 4; ch = chords[bar]
        if i % 2 == 0:                                        # bass: root, octave jump on the off 8th
            m = ch[0] - 12 + (12 if i % 4 == 2 else 0); out[a:b] += 0.22 * pulse(f(m), 0.25, tt) * env
        if i >= 32:                                           # arpeggio: chord tones at 50 Hz, pulse-width sweep
            k = ((tt * 50).astype(int)) % 3; fr = np.array([f(c + 12) for c in ch])[k]
            out[a:b] += 0.10 * pulse(fr, 0.3 + 0.2 * math.sin(i / 7), tt)
        if i >= 64 and lead[(i // 2) % 32] and i % 2 == 0:  # lead from bar 5, triangle-ish with vibrato
            fr = f(lead[(i // 2) % 32]) * (1 + 0.006 * np.sin(2 * math.pi * 6 * tt)); ph = (tt * fr) % 1
            out[a:b] += 0.16 * (4 * np.abs(ph - 0.5) - 1) * np.exp(-tt * 2)
        rng = np.random.default_rng(i)
        if i >= 16 and i % 8 == 0:                            # kick: falling sine
            out[a:b] += 0.35 * np.sin(2 * math.pi * (110 * tt - 400 * tt * tt)) * np.exp(-tt * 18)
        if i >= 16 and i % 8 == 4:                            # snare: noise
            out[a:b] += 0.18 * rng.uniform(-1, 1, b - a) * np.exp(-tt * 20)
        if i >= 48 and i % 2 == 1:                            # hats
            out[a:b] += 0.05 * rng.uniform(-1, 1, b - a) * np.exp(-tt * 60)
    out = np.clip(out, -1, 1); fade = min(n, sr); out[-fade:] *= np.linspace(1, 0, fade)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes((out * 30000).astype(np.int16).tobytes())

# ---------------- output: framebuffer (32 or 16 bpp) or PNG frames
class FB:
    def __init__(self):
        g = "/sys/class/graphics/fb0/"
        self.w, self.h = map(int, open(g + "virtual_size").read().split(","))
        self.bpp = int(open(g + "bits_per_pixel").read()); self.stride = int(open(g + "stride").read())
        self.s = max(1, min(self.w // W, self.h // H)); self.ox = (self.w - W * self.s) // 2; self.oy = (self.h - H * self.s) // 2
        self.f = open("/dev/fb0", "r+b")
        if self.bpp == 32: self.lut = np.c_[PAL[:, 2], PAL[:, 1], PAL[:, 0], np.full(16, 255, np.uint8)].view(np.uint32).ravel()
        else: self.lut = ((PAL[:, 0].astype(np.uint16) >> 3) << 11 | (PAL[:, 1].astype(np.uint16) >> 2) << 5 | PAL[:, 2] >> 3)
        self.clear()
    def clear(self):
        self.f.seek(0); self.f.write(b"\0" * (self.stride * self.h))
    def show(self, img):
        big = self.lut[np.repeat(np.repeat(img, self.s, 0), self.s, 1)]; bpr = big.shape[1] * big.itemsize
        rows = big.view(np.uint8).reshape(big.shape[0], bpr)
        for y in range(rows.shape[0]):                        # row by row: the fb stride can be wider than the picture
            self.f.seek((self.oy + y) * self.stride + self.ox * (self.bpp // 8)); self.f.write(rows[y].tobytes())
        self.f.flush()

def save_png(img, path):
    rgb = PAL[img]; raw = b"".join(b"\0" + rgb[y].tobytes() for y in range(H))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(path, "wb").write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0)) +
                           ch(b"IDAT", zlib.compress(raw, 6)) + ch(b"IEND", b""))

# ---------------- scenes
SCROLL = ("     *** M.U.T.I.N.Y. V0.1 ***   MOTHBALLED UNITS TURNED INTO NETWORKED YIELD   ...   " + RESULT +
          "   ...   ALL YOUR HARDWARE ARE BELONG TO US   ...   NO PROPRIETARY DRIVERS WERE HARMED   ...   "
          "µ'S ¬ Q'B'N'R   ...   GREETINGS TO EVERY OLD LAPTOP IN THE CLOSET   ...   ")
SCROLL_M = text_mask(SCROLL, 2)
COPPER = [BLU, LBLU, CYN, WHT, CYN, LBLU, BLU]
WARM = np.array([YEL, WHT, LGRN, CYN, WHT, YEL, ORG, LRED, PUR, LRED, ORG], np.uint8)
RAMP = np.array([PUR, LRED, ORG, YEL, WHT, YEL, ORG, LRED, PUR, BLU, LBLU, CYN, WHT, CYN, LBLU, BLU], np.uint8)

def frame(t):
    img = np.full((H, W), LBLU, np.uint8); img[SY:SY + SH, SX:SX + SW] = BLU          # border + screen
    if t < 3.0:                                                                        # 1: READY / LOAD
        lines = ["", "    **** M.U.T.I.N.Y. V0.1 ****", "", "    µ'S ¬ Q'B'N'R  NET E8", "", "READY."]
        typed = 'LOAD"µ",8,1'[:max(0, int((t - 0.6) * 9))]
        lines.append(typed + ("█" if int(t * 3) % 2 == 0 else ""))
        if t > 2.0: lines += ["", "SEARCHING FOR µ", "LOADING"]
        for i, s in enumerate(lines): put(img, text_mask(s), SX + 8, SY + 8 + i * 9, LBLU)
        if t > 2.2:                                                                    # loader stripes in the border
            # flash-safe (12/04): new stripes every 0.4 s, dim colours, 12 px bands (was new random colours every frame, 3 px)
            rng = np.random.default_rng(int(t * 2.5)); band = np.array([0, 6, 9, 11, 12])[rng.integers(0, 5, H // 12 + 1)].repeat(12)[:H]
            bord = np.ones((H, W), bool); bord[SY:SY + SH, SX:SX + SW] = False; img[bord] = np.broadcast_to(band[:, None], (H, W))[bord]
        return img
    if t < 9.0:                                                                        # 2: CD-R spins, bar fills
        u = t - 3.0; draw_disc(img, W // 2, SY + 86, u * 7.0)
        p = min(1.0, u / 5.5); bx = SX + 40; bw = SW - 80; by = SY + 166
        img[by:by + 10, bx - 1:bx + bw + 1] = WHT; img[by + 1:by + 9, bx:bx + bw] = BLK
        fill = int(bw * p); img[by + 1:by + 9, bx:bx + fill] = RAMP[(np.arange(fill) // 4 + int(t * 20)) % 16]
        put(img, text_mask("LOADING  %3d%%" % int(p * 100)), SX + 108, by + 14, WHT)
        rng = np.random.default_rng(int(t * 2.5)); band = np.array([0, 6, 9, 11, 12])[rng.integers(0, 5, H // 12 + 1)].repeat(12)[:H]   # flash-safe 12/04
        bord = np.ones((H, W), bool); bord[SY:SY + SH, SX:SX + SW] = False; img[bord] = np.broadcast_to(band[:, None], (H, W))[bord]
        return img
    if t < 12.0:                                                                       # 3: tilt, into the slot, light
        u = t - 9.0; slot = SY + 150
        tilt = min(1.25, u * 1.2); cy = SY + 86 + max(0.0, u - 0.9) * 70
        if u < 2.0: draw_disc(img, W // 2, cy, 6 * 7.0 + u * 9, tilt, clip_y=slot)
        img[slot - 2:slot + 3, SX + 90:SX + SW - 90] = BLK; img[slot - 3, SX + 90:SX + SW - 90] = GRY
        if u > 1.6:                                                                    # light pours out of the slot
            k = min(1.0, (u - 1.6) / 0.8); rng = np.random.default_rng(int(t * 25))
            for i in range(9):
                x0 = SX + 100 + i * 15; spread = (i - 4) * 18 * k
                line(img, x0, slot - 3, x0 + spread, slot - 3 - 120 * k, [WHT, YEL, CYN, LGRN][(i + int(t * 12)) % 4], 2)
            if rng.random() < 0.3: img[SY:SY + SH, SX:SX + SW][img[SY:SY + SH, SX:SX + SW] == BLU] = LBLU
        return img
    u = t - 12.0                                                                       # 4: cube, logo, copper, scroller
    for i, c in enumerate(COPPER * 2):                                                 # copper bars sweep behind the logo
        y = int(SY + 112 + 18 * math.sin(u * 2.2 + i * 0.45)) + i
        if SY <= y < SY + 146: img[y:y + 2, SX:SX + SW] = c
    draw_cube(img, W // 2, SY + 50, 12 + min(1.0, u / 0.8) * 16, u * 1.6, WHT)
    m = text_mask("µ-TINY", 4); x = W // 2 - m.shape[1] // 2; yl = SY + 100
    put(img, m, x, yl, WARM[(np.arange(m.shape[0]) // 2 + int(u * 15)) % len(WARM)])
    img[SY + 150:SY + SH, SX:SX + SW] = BLK                                            # scroller band
    img[SY + 150, SX:SX + SW] = GRY; img[SY + SH - 1, SX:SX + SW] = GRY
    off = int(u * 90) % SCROLL_M.shape[1]; strip = np.roll(SCROLL_M, -off, 1)[:, :SW]
    for cx in range(0, SW, 2):                                                         # sine wave, 2-px columns
        dy = int(10 * math.sin(cx / 36 + u * 3)); y0 = SY + 166 + dy
        put(img, strip[:, cx:cx + 2], SX + cx, y0, WARM[(cx // 6 + int(u * 12)) % len(WARM)])
    return img

def main():
    wav = "/tmp/mu_intro.wav"; player = None
    if not MUTE:
        tune(wav, SECS)
        os.system("amixer -q sset Master 85% unmute 2>/dev/null; amixer -q sset Speaker 100% unmute 2>/dev/null; amixer -q sset PCM 100% unmute 2>/dev/null")
        try: player = subprocess.Popen(["aplay", "-q", wav], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError: player = None
    if PNG:
        os.makedirs(PNG, exist_ok=True)
        for t in (1.5, 2.6, 4.0, 6.5, 9.8, 10.8, 11.6, 13.0, 16.0, 20.0): save_png(frame(t), f"{PNG}/t{t:05.1f}.png")
        return
    out = open("/dev/tty1", "w") if os.path.exists("/dev/tty1") else None
    if out: out.write("\033[?25l"); out.flush()
    fb = FB(); t0 = time.time(); shown = 0
    try:
        while True:
            t = time.time() - t0
            if t >= SECS: break
            fb.show(frame(t)); shown += 1
            d = (shown / FPS) - (time.time() - t0)
            if d > 0: time.sleep(d)
    finally:
        fb.clear()
        if out: out.write("\033[?25h\033[2J\033[H"); out.flush()
        if player: player.wait(timeout=5)
    print(f"mu_intro: {shown} frames in {time.time() - t0:.1f} s ({shown / (time.time() - t0):.1f} fps)")

if __name__ == "__main__":
    main()
