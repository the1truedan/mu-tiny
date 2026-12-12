#!/usr/bin/env python3
"""Status icons for mu_home.py (Dan 12/12: "last known max tok/s with emoji icons for gpu driver bypass success").
Noto Emoji 2D 72 px PNGs (googlefonts/noto-emoji, Apache-2.0; tools/emoji_src/LICENSE.txt, pulled through FluxDown 12/12)
-> usb/fonts/emoji_<h>.bin + .json: one square BGRX tile per icon, already blended onto black, height = the text atlas's h.
  python3 tools/mu_emoji_atlas.py            (needs Pillow; run on the Mac)"""
import json, os
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); F = os.path.join(HERE, "..", "usb", "fonts")
h = json.load(open(os.path.join(F, "atkinson_bold_20.json")))["h"]; s = h - 2          # 1 px air above and below
ICONS = {"⚡": "emoji_u26a1.png",      # GPU bypass worked: llama.cpp ran on Mesa Vulkan, no vendor driver
         "❌": "emoji_u274c.png",      # GPU tried, failed (hang, device lost, no result)
         "\U0001f9e0": "emoji_u1f9e0.png", # CPU only (no Vulkan GPU, or not tried yet)
         "⏳": "emoji_u23f3.png"}      # nothing measured yet
blob, meta = bytearray(), {"h": h, "icons": {}}
for ch, fn in ICONS.items():
    im = Image.open(os.path.join(HERE, "emoji_src", fn)).convert("RGBA").resize((s, s), Image.LANCZOS)
    off = len(blob); w = s + 4                                                      # 2 px gap each side
    for y in range(h):
        for x in range(w):
            if 1 <= y <= s and 2 <= x < s + 2:
                r, g, b, a = im.getpixel((x - 2, y - 1)); blob += bytes((b * a // 255, g * a // 255, r * a // 255, 0))
            else: blob += b"\0\0\0\0"
    meta["icons"][ch] = [off, w]
open(os.path.join(F, f"emoji_{h}.bin"), "wb").write(blob); json.dump(meta, open(os.path.join(F, f"emoji_{h}.json"), "w"))
print(f"{len(ICONS)} icons, {h} px rows, {len(blob)} bytes")
