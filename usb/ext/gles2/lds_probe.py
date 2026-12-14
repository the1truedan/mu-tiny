#!/usr/bin/env python3
"""lds_probe.py: does GLES compute shared memory + barrier() work on this GPU? (Dan 12/14 HD 7570: tiled SSBO matmul came out wrong.)
Each invocation writes sh[tid], barrier, reads sh[G-1-tid] (crosses wavefronts when G > 64). Variants: group 64/128/256,
float vs vec4, 1-D vs 2-D shared array, with and without memoryBarrierShared()."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from glssbo import GL
SRC = """#version 310 es
layout(local_size_x=GS) in; layout(std430, binding=0) writeonly buffer Cb { float c[]; };
shared DECL;
void main(){ int t = int(gl_LocalInvocationID.x), g = int(gl_WorkGroupID.x);
  WRITE; MB barrier(); c[g * GS + t] = READ; }"""
V = {"float1d": ("float sh[GS]", "sh[t] = float(g * 1000 + t)", "sh[GS - 1 - t]"),
     "vec4_1d": ("vec4 sh[GS]", "sh[t] = vec4(float(g * 1000 + t))", "sh[GS - 1 - t].y"),
     "float2d": ("float sh[GS / 16][16]", "sh[t / 16][t % 16] = float(g * 1000 + t)", "sh[(GS - 1 - t) / 16][(GS - 1 - t) % 16]")}
node = sys.argv[1] if len(sys.argv) > 1 else "/dev/dri/renderD128"
G = GL(node); g = G.g; groups = 32
for gs in (64, 128, 256):
  for nm, (decl, wr, rd) in V.items():
    for mb in ("", "memoryBarrierShared();"):
      src = SRC.replace("DECL", decl).replace("WRITE", wr).replace("READ", rd).replace("MB", mb).replace("GS", str(gs))
      try:
        pr = G.prog(src.encode()); g.glUseProgram(pr); cb = G.buf(0, np.full(groups * gs, -7, np.float32))
        g.glDispatchCompute(groups, 1, 1); out = G.read(cb, np.empty(groups * gs, np.float32)).reshape(groups, gs)
        ref = np.array([[gi * 1000 + gs - 1 - t for t in range(gs)] for gi in range(groups)], np.float32)
        bad = int((out != ref).sum()); badt = np.flatnonzero((out != ref).any(0))
        print(f"LDS group={gs} {nm} {'mbs' if mb else 'nombs'}: {'OK' if not bad else f'BAD {bad}/{out.size}'}"
              + ("" if not bad else f" bad lanes {badt[:4].tolist()}..{badt[-2:].tolist()} sample got {out[0, badt[0]]} want {ref[0, badt[0]]}"), flush=True)
      except Exception as e: print(f"LDS group={gs} {nm}: FAIL {e}", flush=True)
