#!/usr/bin/env python3
"""mu_roast.py: the boot roast picture, timed to mu_roast.wav (Dan 12/02). Record scratch = SID-glitch raster bars,
then "BOOM" flashes, then "ROASTED", then both while the synth voice laughs. Draws straight to /dev/fb0 (32 bpp only,
else it just waits out the sound). Stdlib only. Frames are built before the sound starts so the flashes stay in sync.
Called by mu_roast.sh, which sets the volume first."""
import os, random, subprocess, sys, time

M = os.path.dirname(os.path.abspath(__file__))
C64 = [(0, 0, 0), (255, 255, 255), (136, 0, 0), (170, 255, 238), (204, 68, 204), (0, 204, 85), (0, 0, 170),
       (238, 238, 119), (221, 136, 85), (102, 68, 0), (255, 119, 119), (51, 51, 51), (119, 119, 119), (170, 255, 102),
       (0, 136, 255), (187, 187, 187)]   # the C64 palette, 0-15
BLUE, LBLUE, WHITE, RED, YEL = C64[6], C64[14], C64[1], C64[2], C64[7]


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


def bars(W, H, S, seed):
    r = random.Random(seed); out = []; pad = b"\0" * (S - W * 4); y = 0
    while y < H:
        n = r.choice((4, 8, 8, 16, 24)); out.append((px(C64[r.randrange(16)]) * W + pad) * min(n, H - y)); y += n
    return b"".join(out)


def main():
    cue = dict((k, float(v)) for k, v in (l.split() for l in open(f"{M}/mu_roast.cue") if l.strip()))
    W, H, S, bpp = fb_geom()
    draw = bpp == 32 and W > 0 and os.access("/dev/fb0", os.W_OK) and os.path.exists(f"{M}/fsr/font8x8.bin")
    if draw:
        font = open(f"{M}/fsr/font8x8.bin", "rb").read()
        boom = [frame(W, H, S, font, RED, [("BOOM", WHITE, .8, .5)]), frame(W, H, S, font, WHITE, [("BOOM", RED, .8, .5)])]
        roast = [frame(W, H, S, font, BLUE, [("BOOM", LBLUE, .4, .25), ("ROASTED", YEL, .9, .6)]),
                 frame(W, H, S, font, YEL, [("BOOM", BLUE, .4, .25), ("ROASTED", BLUE, .9, .6)])]
        laugh = [frame(W, H, S, font, C64[c], [("BOOM", WHITE, .4, .25), ("ROASTED", WHITE, .9, .6)]) for c in (6, 2, 4, 9, 11)]
        glitch = [bars(W, H, S, i) for i in range(6)]
        fb = open("/dev/fb0", "r+b")
    snd = subprocess.Popen(["aplay", "-q", f"{M}/mu_roast.wav"], stderr=subprocess.DEVNULL)
    t0 = time.monotonic(); i = 0
    while snd.poll() is None:
        t = time.monotonic() - t0
        if draw:
            if t < cue["boom"]:
                f, dt = glitch[i % len(glitch)], .06
            elif t < cue["roasted"]:
                f, dt = boom[i % 2], .12
            elif t < cue["laugh"]:
                f, dt = roast[i % 2], .14
            else:
                f, dt = laugh[i % len(laugh)], .18
            fb.seek(0); fb.write(f); fb.flush()
        else:
            dt = .1
        i += 1; time.sleep(dt)


if __name__ == "__main__":
    sys.exit(main())
