#!/usr/bin/env python3
"""crysis_3dnow_fix.py <Bin32/CrySystem.dll>: stop 32-bit Crysis (build 6156, 1.2.1) from taking its 3DNow! code path.

Dan 12/15. CrySystem's feature-flag function (VA 0x36553630, file offset 0x53630) does `or eax,4` (the 3DNow! bit) whenever its
CPU info says AMD, and CryRenderD3D10 then runs 3DNow! instructions (pswapd, pfmul) that Ryzen and Jaguar/Kabini no longer
have, so the game quits right after its hardware check ("3DNow!: present" in Game.log). Found by SuiMachine (Fixing Crysis,
2019; PCGamingWiki "AMD's 3D Now! fix"); c1-launcher fixes the same thing at load time. This NOPs those 3 bytes so the
SSE/MMX paths run. Patches only when the 19 bytes before it match exactly (idempotent; refuses any other build).
Run it on a per-run copy of the game, never the base image.
"""
import sys

OFF = 0x53630
BEFORE = bytes.fromhex("c1ea04f6c2017403" "83c801" "c1e902f6c1017403")  # 0x3655361d..0x3655362f
ORIG, NOP = bytes.fromhex("83c804"), b"\x90\x90\x90"


def main(path):
    b = bytearray(open(path, "rb").read())
    pre = bytes(b[OFF - len(BEFORE):OFF])
    cur = bytes(b[OFF:OFF + 3])
    if pre != BEFORE:
        print(f"3DNOWFIX|refused|context mismatch at {OFF:#x} (not build 6156 32-bit CrySystem?)|{pre.hex()}")
        return 2
    if cur == NOP:
        print(f"3DNOWFIX|already|{path}")
        return 0
    if cur != ORIG:
        print(f"3DNOWFIX|refused|unexpected bytes {cur.hex()} at {OFF:#x}")
        return 2
    b[OFF:OFF + 3] = NOP
    open(path, "wb").write(b)
    print(f"3DNOWFIX|patched|{path}|{OFF:#x} 83c804 -> 909090")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
