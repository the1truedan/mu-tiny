#!/usr/bin/env python3
"""glssbo.py: GLES 3.1 compute shaders with SSBO stores (Dan 12/14 "ssbo compute first"), on a render node, no window.
For GPUs where OpenCL is broken but GL works (Dell 3668 HD 7570: rusticl r600 drops every global store). Every rung is
checked against numpy, and the output buffer starts as a -7 sentinel, so a dropped store reads BAD, never as a fast number.

  python3 glssbo.py [/dev/dri/renderD128] [n] [reps]        (default 1024, 3 reps)
Rungs: limits; store (c[i]=i); naive (1 output per invocation); vec4 (4 columns per invocation, mad on vec4: VLIW5);
r4v4 (4 rows x vec4 = 16 outputs per invocation, register blocked). Each matmul at local sizes 8x8 (64), 16x8 (128), 16x16 (256).
"""
import ctypes as C, os, sys, time
import numpy as np
P = C.c_void_p
STORE = b"""#version 310 es
layout(local_size_x=64) in; layout(std430, binding=0) writeonly buffer Cb { float c[]; };
void main(){ uint i = gl_GlobalInvocationID.x; c[i] = float(i); }"""
NAIVE = b"""#version 310 es
layout(local_size_x=LX, local_size_y=LY) in; uniform int n;
layout(std430, binding=0) readonly buffer Ab { float a[]; }; layout(std430, binding=1) readonly buffer Bb { float b[]; };
layout(std430, binding=2) writeonly buffer Cb { float c[]; };
void main(){ int col = int(gl_GlobalInvocationID.x), r = int(gl_GlobalInvocationID.y); float s = 0.0;
  for (int k = 0; k < n; k++) s += a[r * n + k] * b[k * n + col]; c[r * n + col] = s; }"""
VEC4 = b"""#version 310 es
layout(local_size_x=LX, local_size_y=LY) in; uniform int n;
layout(std430, binding=0) readonly buffer Ab { float a[]; }; layout(std430, binding=1) readonly buffer Bb { vec4 b[]; };
layout(std430, binding=2) writeonly buffer Cb { vec4 c[]; };
void main(){ int c4 = int(gl_GlobalInvocationID.x), r = int(gl_GlobalInvocationID.y), n4 = n / 4; vec4 s = vec4(0.0);
  for (int k = 0; k < n; k++) s += a[r * n + k] * b[k * n4 + c4]; c[r * n4 + c4] = s; }"""
R4V4 = b"""#version 310 es
layout(local_size_x=LX, local_size_y=LY) in; uniform int n;
layout(std430, binding=0) readonly buffer Ab { float a[]; }; layout(std430, binding=1) readonly buffer Bb { vec4 b[]; };
layout(std430, binding=2) writeonly buffer Cb { vec4 c[]; };
void main(){ int c4 = int(gl_GlobalInvocationID.x), r = int(gl_GlobalInvocationID.y) * 4, n4 = n / 4;
  vec4 s0 = vec4(0.0), s1 = vec4(0.0), s2 = vec4(0.0), s3 = vec4(0.0);
  for (int k = 0; k < n; k++) { vec4 bv = b[k * n4 + c4];
    s0 += a[r * n + k] * bv; s1 += a[(r + 1) * n + k] * bv; s2 += a[(r + 2) * n + k] * bv; s3 += a[(r + 3) * n + k] * bv; }
  c[r * n4 + c4] = s0; c[(r + 1) * n4 + c4] = s1; c[(r + 2) * n4 + c4] = s2; c[(r + 3) * n4 + c4] = s3; }"""
# Shared-memory tiled (Dan 12/14 "shared mem tiled ssbo at 128"): 16x8 = 128 invocations, each RM rows x vec4 of C, so one group
# writes a (8*RM) x 64 tile; K steps TK at a time through shared memory (A tile TM x TK floats, B tile TK x 16 vec4).
TILED = b"""#version 310 es
#define TM (TY * RM)
layout(local_size_x=16, local_size_y=TY) in; uniform int n;
layout(std430, binding=0) readonly buffer Ab { float a[]; }; layout(std430, binding=1) readonly buffer Bb { vec4 b[]; };
layout(std430, binding=2) writeonly buffer Cb { vec4 c[]; };
shared float As[TM][TK]; shared vec4 Bs[TK][16];
void main(){ int tx = int(gl_LocalInvocationID.x), ty = int(gl_LocalInvocationID.y), tid = ty * 16 + tx, NT = 16 * TY, n4 = n / 4;
  int row0 = int(gl_WorkGroupID.y) * TM, c40 = int(gl_WorkGroupID.x) * 16; vec4 s[RM];
  for (int r = 0; r < RM; r++) s[r] = vec4(0.0);
  for (int k0 = 0; k0 < n; k0 += TK) {
    for (int i = tid; i < TM * TK; i += NT) { int r = i / TK, k = i - r * TK; As[r][k] = a[(row0 + r) * n + k0 + k]; }
    for (int i = tid; i < TK * 16; i += NT) { int k = i / 16, cc = i - k * 16; Bs[k][cc] = b[(k0 + k) * n4 + c40 + cc]; }
    memoryBarrierShared(); barrier();
    for (int k = 0; k < TK; k++) { vec4 bv = Bs[k][tx]; for (int r = 0; r < RM; r++) s[r] += As[ty * RM + r][k] * bv; }
    memoryBarrierShared(); barrier(); }
  for (int r = 0; r < RM; r++) c[(row0 + ty * RM + r) * n4 + c40 + tx] = s[r]; }"""
SSBO, DYN_COPY, MAP_READ = 0x90D2, 0x88EA, 0x0001


class GL:
  def __init__(s, node):
    gbm = C.CDLL("libgbm.so.1"); e = C.CDLL("libEGL.so.1"); s.g = g = C.CDLL("libGLESv2.so.2")
    gbm.gbm_create_device.restype = P; e.eglGetProcAddress.restype = P; e.eglInitialize.argtypes = [P, P, P]
    e.eglChooseConfig.argtypes = [P, P, P, C.c_int, P]; e.eglCreateContext.restype = P; e.eglCreateContext.argtypes = [P, P, P, P]; e.eglMakeCurrent.argtypes = [P] * 4
    s.fd = os.open(node, os.O_RDWR | os.O_CLOEXEC); dev = P(gbm.gbm_create_device(s.fd))
    gp = e.eglGetProcAddress(b"eglGetPlatformDisplayEXT"); d = P(C.CFUNCTYPE(P, C.c_uint, P, P)(gp)(0x31D7, dev, None))
    assert d.value and e.eglInitialize(d, None, None), "no EGL"; e.eglBindAPI(0x30A0); cfg = P(); n = C.c_int()
    assert e.eglChooseConfig(d, (C.c_int * 3)(0x3040, 0x40, 0x3038), C.byref(cfg), 1, C.byref(n)) and n.value, "no ES3 config"
    cx = P(e.eglCreateContext(d, cfg, None, (C.c_int * 5)(0x3098, 3, 0x30FB, 1, 0x3038))); assert cx.value, "no GLES 3.1 context"
    assert e.eglMakeCurrent(d, None, None, cx)
    g.glGetString.restype = C.c_char_p; s.name = g.glGetString(0x1F01).decode(); s.ver = g.glGetString(0x1F02).decode()
    g.glShaderSource.argtypes = [C.c_uint, C.c_int, P, P]; g.glBufferData.argtypes = [C.c_uint, C.c_ssize_t, P, C.c_uint]
    g.glMapBufferRange.restype = P; g.glMapBufferRange.argtypes = [C.c_uint, C.c_ssize_t, C.c_ssize_t, C.c_uint]
    g.glGetUniformLocation.argtypes = [C.c_uint, C.c_char_p]; g.glDispatchCompute.argtypes = [C.c_uint] * 3; g.glMemoryBarrier.argtypes = [C.c_uint]

  def lim(s):
    g = s.g; v = C.c_int(); out = {}
    for nm, e in (("invocations", 0x90EB), ("shared_bytes", 0x8262), ("ssbo_bytes", 0x90DE)):
      g.glGetIntegerv(e, C.byref(v)); out[nm] = v.value
    sz = [];
    for i in range(3): g.glGetIntegeri_v(0x91BF, i, C.byref(v)); sz.append(v.value)
    out["size"] = sz; return out

  def prog(s, src):
    g = s.g; h = g.glCreateShader(0x91B9); p = C.c_char_p(src); g.glShaderSource(h, 1, C.byref(p), None); g.glCompileShader(h)
    ok = C.c_int(); g.glGetShaderiv(h, 0x8B81, C.byref(ok)); log = C.create_string_buffer(3000); g.glGetShaderInfoLog(h, 3000, None, log)
    if not ok.value: raise RuntimeError("compile: " + log.value.decode()[:300])
    pr = g.glCreateProgram(); g.glAttachShader(pr, h); g.glLinkProgram(pr); g.glGetProgramiv(pr, 0x8B82, C.byref(ok))
    if not ok.value: g.glGetProgramInfoLog(pr, 3000, None, log); raise RuntimeError("link: " + log.value.decode()[:300])
    return pr

  def buf(s, binding, arr):
    g = s.g; b = C.c_uint(); g.glGenBuffers(1, C.byref(b)); g.glBindBuffer(SSBO, b); g.glBufferData(SSBO, arr.nbytes, arr.ctypes.data, DYN_COPY)
    g.glBindBufferBase(SSBO, binding, b); return b.value

  def read(s, b, like):
    g = s.g; g.glMemoryBarrier(0xFFFFFFFF); g.glBindBuffer(SSBO, b); ptr = g.glMapBufferRange(SSBO, 0, like.nbytes, MAP_READ)
    if not ptr: raise RuntimeError(f"map failed, glGetError 0x{g.glGetError():x}")
    out = np.empty_like(like); C.memmove(out.ctypes.data, ptr, like.nbytes); g.glUnmapBuffer(SSBO); return out


def main():
  a = sys.argv[1:]; node = a.pop(0) if a and a[0].startswith("/dev/") else "/dev/dri/renderD128"
  n = int(a[0]) if a else 1024; reps = int(a[1]) if len(a) > 1 else 3
  G = GL(node); g = G.g; L = G.lim()
  print(f"SSBO {G.name} | {G.ver} | max invocations {L['invocations']} size {L['size']} | shared {L['shared_bytes']} B | ssbo {L['ssbo_bytes'] >> 20} MB", flush=True)
  # store rung
  N = 64 * 1024; sent = np.full(N, -7, np.float32); cb = G.buf(0, sent); pr = G.prog(STORE); g.glUseProgram(pr)
  g.glDispatchCompute(N // 64, 1, 1); out = G.read(cb, sent)
  print(f"SSBO store c[i]=i over {N}: {'OK' if np.array_equal(out, np.arange(N, dtype=np.float32)) else 'BAD'} "
        f"(sentinel left {int((out == -7).sum())}) glGetError 0x{g.glGetError():x}", flush=True)
  rng = np.random.default_rng(7); A = rng.standard_normal((n, n), dtype=np.float32); B = rng.standard_normal((n, n), dtype=np.float32); R = A @ B
  ab, bb = G.buf(0, A), G.buf(1, B)
  only = os.environ.get("SSBO_ONLY", "")
  if only == "store": print("SSBO_DONE", flush=True); return
  runs = [] if only == "tiled" else [(kn, src, px, py, lx, ly) for kn, src, px, py in (("naive", NAIVE, 1, 1), ("vec4", VEC4, 4, 1), ("r4v4", R4V4, 4, 4))
                                     for lx, ly in ((8, 8), (16, 8), (16, 16))]
  for ty in (4, 8):      # 16x4 = 64 (one wavefront, control) and 16x8 = 128
    for rm in (4, 8):
      for tk in (8, 16):
        runs.append((f"tiled_rm{rm}_tk{tk}", TILED.replace(b"#define TM", b"#define TY %d\n#define RM %d\n#define TK %d\n#define TM" % (ty, rm, tk)), 4, rm, 16, ty))
  for kn, src, perx, pery, lx, ly in runs:
      tag = f"SSBO {kn} n={n} local={lx}x{ly}({lx * ly})"
      if lx * ly > L["invocations"]: print(f"{tag}: skip, over max invocations", flush=True); continue
      try:
        pr = G.prog(src.replace(b"LX", str(lx).encode()).replace(b"LY", str(ly).encode())); g.glUseProgram(pr)
        g.glUniform1i(g.glGetUniformLocation(pr, b"n"), n); cb = G.buf(2, np.full(n * n, -7, np.float32))
        gx, gy = n // perx // lx, n // pery // ly
        g.glDispatchCompute(gx, gy, 1); g.glFinish(); out = G.read(cb, A.ravel())
        t = time.time()
        for _ in range(reps): g.glDispatchCompute(gx, gy, 1)
        g.glFinish(); dt = (time.time() - t) / reps
        out = out.reshape(n, n); bad = int((np.abs(out - R) > 1e-3 * (np.abs(R) + 1) * np.sqrt(n) / 8).sum())
        print(f"{tag}: {2 * n ** 3 / dt / 1e9:.1f} GFLOPS {'OK' if not bad else f'BAD {bad}/{n * n}, sentinel left {int((out == -7).sum())}'} "
              f"({dt * 1e3:.1f} ms) maxerr {float(np.max(np.abs(out - R) / (np.abs(R) + 1))):.2e} glErr 0x{g.glGetError():x}", flush=True)
        g.glDeleteProgram(pr)
      except Exception as e: print(f"{tag}: FAIL {e}", flush=True)
  print("SSBO_DONE", flush=True)


if __name__ == "__main__":
  main()
