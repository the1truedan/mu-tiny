#!/usr/bin/env python3
"""cs_parse.py DUMP [evergreend.h]: decode a cs_dump.so capture (r600/evergreen PM4) into packets, register writes and relocs.
Prints, per submission, every packet, and the register state at each DISPATCH_DIRECT. (Dan 12/14 HD 7570 disaggregation.)"""
import re, struct, sys
OPS = {0x10: "NOP", 0x15: "DISPATCH_DIRECT", 0x16: "DISPATCH_INDIRECT", 0x43: "SURFACE_SYNC", 0x46: "EVENT_WRITE",
       0x47: "EVENT_WRITE_EOP", 0x68: "SET_CONFIG_REG", 0x69: "SET_CONTEXT_REG", 0x6A: "SET_ALU_CONST", 0x6B: "SET_BOOL_CONST",
       0x6C: "SET_LOOP_CONST", 0x6D: "SET_RESOURCE", 0x6E: "SET_SAMPLER", 0x6F: "SET_CTL_CONST", 0x12: "CONTEXT_CONTROL",
       0x13: "INDEX_BASE", 0x2D: "DRAW_INDEX_AUTO", 0x37: "MEM_WRITE", 0x3C: "WAIT_REG_MEM", 0x40: "COND_WRITE",
       0x41: "EVENT_WRITE_EOS", 0x58: "SET_APPEND_CNT", 0x22: "COPY_DW", 0x32: "CP_DMA", 0x50: "DMA_DATA"}
BASE = {0x68: 0x8000, 0x69: 0x28000, 0x6D: 0x30000, 0x6E: 0x3C000, 0x6F: 0x3CFF0, 0x6A: 0x30000, 0x6B: 0x3CF80, 0x6C: 0x3E200}
def names(h):
    m = {}
    for l in open(h):
        r = re.match(r"#define\s+R_([0-9A-F]{6})_(\w+)\s", l)
        if r: m.setdefault(int(r.group(1), 16), r.group(2))
    return m
def subs(path):
    b = open(path, "rb").read(); o = 0
    while o < len(b):
        magic, seq, n = struct.unpack_from("<3I", b, o); o += 12; assert magic == 0x31445343, hex(magic); ch = {}
        for _ in range(n):
            cid, ln = struct.unpack_from("<2I", b, o); o += 8; ch.setdefault(cid, []).append(list(struct.unpack_from(f"<{ln}I", b, o))); o += 4 * ln
        yield seq, ch
def packets(ib):
    i = 0
    while i < len(ib):
        h = ib[i]; t = h >> 30
        if t == 3:
            op, cnt = (h >> 8) & 0xFF, ((h >> 16) & 0x3FFF) + 1; yield op, ib[i + 1:i + 1 + cnt]; i += 1 + cnt
        elif t == 2: i += 1
        elif t == 0:
            cnt = ((h >> 16) & 0x3FFF) + 1; yield ("T0", (h & 0xFFFF) << 2), ib[i + 1:i + 1 + cnt]; i += 1 + cnt
        else: yield ("?", h), []; i += 1
def main():
    path = sys.argv[1]; N = names(sys.argv[2]) if len(sys.argv) > 2 else {}
    for seq, ch in subs(path):
        relocs = [r[k:k + 4] for r in ch.get(1, []) for k in range(0, len(r), 4)]
        print(f"=== submission {seq}: chunks {sorted(ch)} relocs {len(relocs)}")
        for j, r in enumerate(relocs): print(f"  reloc {j}: handle {r[0]} read 0x{r[1]:x} write 0x{r[2]:x} flags 0x{r[3]:x}")
        state = {}
        for ib in ch.get(2, []):
            for op, body in packets(ib):
                if isinstance(op, tuple): print(f"  {op[0]} {op[1]:#x} {[hex(x) for x in body]}"); continue
                nm = OPS.get(op, f"OP_{op:#x}")
                if op in BASE and body:
                    reg = BASE[op] + body[0] * 4
                    for k, v in enumerate(body[1:]):
                        a = reg + 4 * k; state[a] = v; print(f"  {nm:16s} {a:#07x} {N.get(a, '?'):34s} = {v:#010x}")
                elif op == 0x10 and body: print(f"  NOP (reloc idx {body[0] // 4 if body[0] % 4 == 0 else body[0]}) {[hex(x) for x in body]}")
                else:
                    print(f"  {nm} {[hex(x) for x in body]}")
                    if op == 0x15:
                        print(f"  --- state at DISPATCH ({len(state)} regs)")
                        for a in sorted(state): print(f"  STATE {a:#07x} {N.get(a, '?'):34s} = {state[a]:#010x}")
main()
