#!/usr/bin/env python3
"""aub_gen5.py FILE.aub: decode the Gen5 (Ironlake) media-pipeline batches in an intel_dump_gpu capture (Dan 12/11
batch diff). Mesa's aubinator has no Gen4/5 command tables unless crocus (and so LLVM/CLC) is built, so this walks the
legacy AUB trace blocks itself: rebuilds GTT memory from DATA_WRITE blocks, follows each ring COMMAND_WRITE's
MI_BATCH_BUFFER_START, and decodes the media-pipeline commands plus the state they point at (VFE, interface
descriptors, binding table, SURFACE_STATE)."""
import struct, sys

CMD_AUB = 7 << 29
TRACE_BLOCK = CMD_AUB | (1 << 23) | (0x41 << 16)
OP_DATA, OP_CMD = 1, 2

def parse(path):
    b = open(path, "rb").read(); i = 0; mem = {}; execs = []
    while i + 4 <= len(b):
        d0 = struct.unpack_from("<I", b, i)[0]
        if d0 >> 29 != 7: i += 4; continue
        n = (d0 & 0xFFFF) + 2
        hdr = struct.unpack_from("<%dI" % n, b, i); i += 4 * n
        if d0 & 0xFFFF0000 == TRACE_BLOCK:
            op, addr, size = hdr[1] & 0xFF, hdr[3], hdr[4]
            data = b[i:i + size]; i += (size + 3) & ~3
            if op == OP_DATA:
                for o in range(0, len(data) - 3, 4):
                    mem[addr + o] = struct.unpack_from("<I", data, o)[0]
            elif op == OP_CMD:
                w = struct.unpack_from("<%dI" % (len(data) // 4), data)
                for k, x in enumerate(w):
                    if x >> 23 == 0x31 and k + 1 < len(w):   # MI_BATCH_BUFFER_START
                        execs.append((w[k + 1] & ~3, dict(mem)))
    return execs

def rd(m, a, n=1): return [m.get(a + 4 * k, 0) for k in range(n)]

def surface(m, a):
    s = rd(m, a, 6)
    return ("type %d fmt 0x%03x base 0x%08x %dx%d pitch %d tiled %d walk %s | ss4 0x%08x ss5 0x%08x" %
            (s[0] >> 29, (s[0] >> 18) & 0x1FF, s[1], ((s[2] >> 6) & 0x1FFF) + 1, ((s[2] >> 19) & 0x1FFF) + 1,
             ((s[3] >> 3) & 0x1FFFF) + 1, (s[3] >> 1) & 1, "Y" if s[3] & 1 else "X", s[4], s[5]))

def decode(batch, m, out):
    a = batch; sba = {}; mo = 0; seq = []; first_mo = None
    for _ in range(20000):
        d = m.get(a, 0); t = d >> 29
        if t == 0:
            op = (d >> 23) & 0x3F
            if op == 0x0A: seq.append("MI_BATCH_BUFFER_END"); break
            name = {0: "MI_NOOP", 4: "MI_FLUSH", 0x20: "MI_STORE_DWORD_IMM", 0x22: "MI_LOAD_REGISTER_IMM"}.get(op, "MI_0x%02x" % op)
            ln = 1 if op < 0x10 else (d & 0x3F) + 2
            if op == 4: name += "(0x%03x)" % (d & 0x7FF)
            if not seq or seq[-1] != name or op != 0: seq.append(name)
            a += 4 * ln; continue
        if t != 3:
            seq.append("?? 0x%08x" % d); a += 4; continue
        key = (d >> 16) & 0x1FFF; ln = (d & 0xFF) + 2
        if key == 0x0904: seq.append("PIPELINE_SELECT(%s)" % ("media" if d & 3 == 1 else "3d" if d & 3 == 0 else d & 3)); a += 4; continue
        w = rd(m, a, ln)
        if key == 0x0101:
            sba = {"general": w[1] & ~0xFFF, "surface": w[2] & ~0xFFF, "indirect": w[3] & ~0xFFF, "instruction": w[4] & ~0xFFF}
            seq.append("STATE_BASE_ADDRESS " + " ".join("%s=0x%x" % kv for kv in sba.items()))
        elif key == 0x0000: seq.append("URB_FENCE vfe_fence=%d cs_fence=%d realloc=0x%x" % ((w[2] >> 10) & 0x3FF, (w[2] >> 20) & 0x7FF, d & 0x3F00))
        elif key == 0x0001: seq.append("CS_URB_STATE entry_size=%d n=%d" % (((w[1] >> 4) & 0x1F) + 1, w[1] & 7))
        elif key == 0x0002: seq.append("CONSTANT_BUFFER valid=%d ptr=0x%08x" % ((d >> 8) & 1, w[1] if ln > 1 else 0))
        elif key == 0x1000:
            vfe = w[2] & ~0xF; v = rd(m, vfe, 3)
            seq.append("MEDIA_STATE_POINTERS dw1=0x%08x vfe=0x%08x" % (w[1], w[2]))
            idt = v[2] & ~0xF
            seq.append("  VFE dw0=0x%08x max_threads=%d urb_entries=%d urb_alloc=%d mode=%d children=%d idt=0x%08x" %
                       (v[0], ((v[1] >> 25) & 0x7F) + 1, (v[1] >> 9) & 0xFF, ((v[1] >> 4) & 0x1F) + 1, (v[1] >> 2) & 1, (v[1] >> 1) & 1, v[2]))
            for k in range(2):
                desc = rd(m, idt + 16 * k, 4)
                if not any(desc): continue
                kp = desc[0] & ~0x3F; bt = desc[3] & ~0x1F; nbt = desc[3] & 0x1F
                seq.append("  IDESC[%d] kernel=0x%08x grf_blocks=%d first_insn=%08x %08x sampler_ptr=0x%08x n_samplers=%d bt=0x%x n_bt=%d" %
                           (k, kp, (desc[0] >> 1) & 7, *rd(m, kp, 2), desc[2] & ~0x1F, (desc[2] >> 2) & 7, bt, nbt))
                base = sba.get("surface", 0)
                for e in range(min(nbt or 8, 12)):
                    off = m.get(base + bt + 4 * e, 0)
                    if off: seq.append("    BT[%d] -> 0x%x: %s" % (e, off, surface(m, base + off)))
        elif key == 0x1100:
            mo += 1
            if first_mo is None: first_mo = w
        elif key == 0x1A00 or (d >> 16) == 0x7A00: seq.append("PIPE_CONTROL 0x%08x" % w[1] if ln > 1 else "PIPE_CONTROL")
        else: seq.append("CMD key=0x%04x len=%d dw0=0x%08x" % (key, ln, d))
        if key != 0x1100 and mo:
            seq.insert(len(seq) - 1, "MEDIA_OBJECT x%d (first: %s)" % (mo, " ".join("%08x" % x for x in first_mo[:8]))); mo = 0; first_mo = None
        a += 4 * ln
    if mo: seq.append("MEDIA_OBJECT x%d (first: %s)" % (mo, " ".join("%08x" % x for x in first_mo[:8])))
    print("== batch 0x%08x" % batch, file=out)
    for s in seq: print("  " + s, file=out)

if __name__ == "__main__":
    for path in sys.argv[1:]:
        ex = parse(path); print("#### %s: %d execs" % (path, len(ex)))
        for batch, m in ex: decode(batch, m, sys.stdout)
