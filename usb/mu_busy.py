#!/usr/bin/env python3
# mu_busy.py "TEXT": solid black panel, the µ cube in the centre, one line of text under it (Dan 12/10: "a solid black screen
# with the µ cube in center to show that tests are running without using too many resources"). Draws ONE frame to /dev/fb0
# and exits: no loop, no animation, so it costs nothing while the AI / vision / video tests run. Any fb size (32 bpp).
# Cube = the non-black box of mu_cube.fb (1376x768 BGRX, the GRUB picture), scaled down if the panel is short.
# Text = fsr/font8x8.bin (96 glyphs from ' ', MSB = left), drawn 2x, upper case. Quiet no-op if anything is missing.
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
def sysfs(k):
    return open(f"/sys/class/graphics/fb0/{k}").read().strip()
try:
    W, H = (int(v) for v in sysfs("virtual_size").split(","))
    S = int(sysfs("stride")); B = int(sysfs("bits_per_pixel"))
except (OSError, ValueError):
    sys.exit(0)
if B != 32:
    sys.exit(0)
frame = bytearray(S * H)                                     # black (BGRX 0,0,0,0)
try:
    src = open(f"{HERE}/mu_cube.fb", "rb").read(); SW, SH = 1376, 768
    x0, y0, x1, y1 = 474, 62, 890, 570                       # the cube + M.U.T.I.N.Y. title; rows 583-602 are the Acer's baked-in
                                                             # "acer-cb-4g" subtitle (GRUB picture made on the Acer), left out (12/10)
    cw, ch = x1 - x0, y1 - y0
    k = max(1, -(-ch // max(1, int(H * 0.6))))               # integer downscale so the cube fits 60% of the height
    ow, oh = cw // k, ch // k; ox, oy = (W - ow) // 2, max(0, (H - oh) // 2 - H // 16)
    for y in range(oh):
        sy = y0 + y * k; srow = src[sy * SW * 4:(sy + 1) * SW * 4]
        if k == 1:
            row = srow[x0 * 4:(x0 + ow) * 4]
        else:
            row = b"".join(srow[(x0 + x * k) * 4:(x0 + x * k) * 4 + 4] for x in range(ow))
        row = bytes(0 if i % 4 != 3 and v < 24 else v for i, v in enumerate(row))   # near-black background -> black
        o = (oy + y) * S + ox * 4; frame[o:o + len(row)] = row
    ty = oy + oh + 16
except (OSError, ValueError):
    ty = H // 2
def dmi(k):
    try: return open(f"/sys/class/dmi/id/{k}").read().strip()
    except OSError: return ""
# this PC, read live (Dan 12/10: the Dell showed "acer-cb-4g"): vendor + model, e.g. "DELL INC. INSPIRON 5555", else the host name
pc = " ".join(x for x in (dmi("sys_vendor"), dmi("product_name")) if x and "o.e.m" not in x.lower()) or os.uname().nodename
text = " ".join(sys.argv[1:]).upper()[: max(1, W // 16 - 2)]
def line(text, ty, col):
    tx = (W - len(text) * 16) // 2
    for n, c in enumerate(text):
        g = ord(c) - 32
        if not 0 <= g < 96: continue
        for r in range(8):
            bits = font[g * 8 + r]
            for b in range(8):
                if bits << b & 128:
                    for dy in range(2):
                        o = (ty + r * 2 + dy) * S + (tx + n * 16 + b * 2) * 4
                        if 0 <= o and o + 8 <= len(frame): frame[o:o + 8] = col * 2
try:
    font = open(f"{HERE}/fsr/font8x8.bin", "rb").read()
    line(pc.upper()[: max(1, W // 16 - 2)], ty, bytes((200, 190, 90, 0)))   # BGRX: the cube's cyan, under the title
    line(text, ty + 40, bytes((90, 220, 120, 0)))                          # BGRX: soft green
except OSError:
    pass
try:
    with open("/dev/tty1", "w") as t: t.write("\033[?25l")
    with open("/dev/fb0", "wb") as f: f.write(frame)
except OSError:
    pass
