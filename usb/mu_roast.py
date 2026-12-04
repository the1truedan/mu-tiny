#!/usr/bin/env python3
"""mu_roast.py: the boot roast picture, timed to mu_roast.wav (Dan 12/02). Record scratch = SID-glitch raster bars,
then "BOOM" appears, then "ROASTED", and its letters change colour while the synth voice laughs (flash-safe 12/04). Draws straight to /dev/fb0 (32 bpp only,
else it just waits out the sound). Stdlib only. Frames are built before the sound starts so the flashes stay in sync.
Called by mu_roast.sh, which sets the volume first."""
import os, random, subprocess, sys, time

M = os.path.dirname(os.path.abspath(__file__))
C64 = [(0, 0, 0), (255, 255, 255), (136, 0, 0), (170, 255, 238), (204, 68, 204), (0, 204, 85), (0, 0, 170),
       (238, 238, 119), (221, 136, 85), (102, 68, 0), (255, 119, 119), (51, 51, 51), (119, 119, 119), (170, 255, 102),
       (0, 136, 255), (187, 187, 187)]   # the C64 palette, 0-15
BLUE, LBLUE, WHITE, RED, YEL = C64[6], C64[14], C64[1], C64[2], C64[7]
SAFE_DT = 0.34   # flash safety: at most ~3 picture changes a second, ever


def rd(p, d=""):
    try:
        return open(p).read().strip()
    except OSError:
        return d


def px(c):
    return bytes((c[2], c[1], c[0], 0))   # BGRX


def fb_geom():
    try:
        w, h = (int(v) for v in rd("/sys/class/graphics/fb0/virtual_size").split(","))
        return w, h, int(rd("/sys/class/graphics/fb0/stride")), int(rd("/sys/class/graphics/fb0/bits_per_pixel"))
    except ValueError:
        return 0, 0, 0, 0


def frame(W, H, S, font, bg, lines):
    """lines: [(text, fg, width_fraction, y_center_fraction)]. Big block letters from the player's 8x8 font."""
    bgp = px(bg); pad = b"\0" * (S - W * 4)
    rows = [bgp * W + pad] * H
    for text, fg, wf, yc in lines:
        s = max(1, int(W * wf) // (len(text) * 8)); tw = len(text) * 8 * s
        x0 = (W - tw) // 2; y0 = int(H * yc) - 4 * s; fgp = px(fg)
        for gy in range(8):
            seg = bytearray()
            for ch in text:
                o = (ord(ch) - 32) * 8 + gy
                b = font[o] if 0 <= o < len(font) else 0
                for gx in range(8):
                    seg += (fgp if b >> (7 - gx) & 1 else bgp) * s
            row = bgp * x0 + bytes(seg) + bgp * (W - x0 - tw) + pad
            for k in range(s):
                y = y0 + gy * s + k
                if 0 <= y < H:
                    rows[y] = row
    return b"".join(rows)


def bars(W, H, S, seed):   # dim, wide bars only (no fine high-contrast stripes)
    r = random.Random(seed); out = []; pad = b"\0" * (S - W * 4); y = 0
    while y < H:
        n = r.choice((16, 24, 32, 48)); out.append((px(C64[r.choice((0, 6, 9, 11, 12))]) * W + pad) * min(n, H - y)); y += n
    return b"".join(out)


def main():
    cue = dict((k, float(v)) for k, v in (l.split() for l in open(f"{M}/mu_roast.cue") if l.strip()))
    W, H, S, bpp = fb_geom()
    draw = bpp == 32 and W > 0 and os.access("/dev/fb0", os.W_OK) and os.path.exists(f"{M}/fsr/font8x8.bin")
    if draw:
        font = open(f"{M}/fsr/font8x8.bin", "rb").read()
        # Flash-safe (Dan 12/04 "no seizure enducing ... can't happen in a demo at spectrum store before a stranger"): no full-screen
        # colour swaps and no red fields. One steady blue background; BOOM and ROASTED appear on their cue and stay; during the laugh only
        # the ROASTED letters change colour, between light colours of similar brightness, twice a second. Scratch bars are dim, change
        # 2.5 times a second. The picture never changes faster than SAFE_DT, whatever the timings below say.
        boom = [frame(W, H, S, font, BLUE, [("BOOM", WHITE, .8, .5)])]
        roast = [frame(W, H, S, font, BLUE, [("BOOM", LBLUE, .4, .25), ("ROASTED", YEL, .9, .6)])]
        laugh = [frame(W, H, S, font, BLUE, [("BOOM", LBLUE, .4, .25), ("ROASTED", C64[c], .9, .6)]) for c in (7, 1, 13, 3, 15)]
        glitch = [bars(W, H, S, i) for i in range(6)]
        fb = open("/dev/fb0", "r+b")
    snd = subprocess.Popen(["aplay", "-q", f"{M}/mu_roast.wav"], stderr=subprocess.DEVNULL)
    t0 = time.monotonic(); i = 0; last = None; shown = 0.0
    while snd.poll() is None:
        t = time.monotonic() - t0
        if draw:
            if t < cue["boom"]:
                f, dt = glitch[i % len(glitch)], .4
            elif t < cue["roasted"]:
                f, dt = boom[0], .1
            elif t < cue["laugh"]:
                f, dt = roast[0], .1
            else:
                f, dt = laugh[(i // 5) % len(laugh)], .1          # a new colour every 0.5 s
            if f is not last and time.monotonic() - shown >= SAFE_DT:
                fb.seek(0); fb.write(f); fb.flush(); last, shown = f, time.monotonic()
        else:
            dt = .1
        i += 1; time.sleep(dt)


if __name__ == "__main__":
    sys.exit(main())
