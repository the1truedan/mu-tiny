#!/usr/bin/env python3
"""glcompute.py: matrix multiply on a GPU that has only GLES2 (no Vulkan, no OpenCL), as render-to-texture passes.
Step 2 of ext/gles2/PLAN.md (Dan 12/11 "GFLOPS all the mothballed units"). EGL on a render node + GBM, no window system.

C (MxN) = A (MxK) @ B (KxN), float32. A is a K/4 x M RGBA float texture (4 k values per texel), B is stored transposed the
same way (K/4 x N). Each fragment of the N/4 x M output computes 4 outputs of one row. K is split into blocks of KB texels per
pass (keeps each draw short: Gen5 has no compute preemption), partial sums ping-pong between two float render targets.
Needs OES_texture_float and a float color buffer; the script says so and exits 2 if the driver has neither.

  python3 glcompute.py [/dev/dri/renderD128] [M N K] [reps]      (default 1024 1024 1024, 10 reps)
Prints: GLCOMPUTE <renderer> MxNxK <ms> ms <GFLOPS> GFLOPS  maxerr <rel> vs numpy  <OK|BAD>
"""
import ctypes as C, os, sys, time
import numpy as np
P = C.c_void_p
VS = b"attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }"
FS = b"""precision highp float;
uniform sampler2D A; uniform sampler2D Bt; uniform sampler2D Pr; uniform vec2 aSz; uniform vec2 bSz; uniform vec2 oSz;
uniform float k0; uniform float first;
void main(){
  vec2 o = floor(gl_FragCoord.xy);
  vec4 acc = first > 0.5 ? vec4(0.0) : texture2D(Pr, (o + 0.5) / oSz);
  float ay = (o.y + 0.5) / aSz.y; float b0 = (4.0 * o.x + 0.5) / bSz.y, db = 1.0 / bSz.y;
  for (int t = 0; t < KB; t++) {
    float kx = (k0 + float(t) + 0.5) / aSz.x; vec4 a = texture2D(A, vec2(kx, ay));
    acc.x += dot(a, texture2D(Bt, vec2(kx, b0)));
    acc.y += dot(a, texture2D(Bt, vec2(kx, b0 + db)));
    acc.z += dot(a, texture2D(Bt, vec2(kx, b0 + 2.0 * db)));
    acc.w += dot(a, texture2D(Bt, vec2(kx, b0 + 3.0 * db)));
  }
  gl_FragColor = acc; }
"""
# Packed path (Dan 12/11; Ironlake and other GLES 2.0-only chips have no float color buffer): one output per fragment, whole K in
# one loop (no float partial sums to store), the float32 result written as 4 exact bytes: sign+exponent, then 24 mantissa bits.
FSP = b"""precision highp float;
uniform sampler2D A; uniform sampler2D Bt; uniform vec2 aSz; uniform vec2 bSz;
vec4 enc(float x){
  if (x == 0.0) return vec4(0.0);
  float s = x < 0.0 ? 128.0 : 0.0; float ax = abs(x); float e = floor(log2(ax)); float m = ax * exp2(-e);
  if (m >= 2.0) { m *= 0.5; e += 1.0; } if (m < 1.0) { m *= 2.0; e -= 1.0; }
  e = clamp(e + 64.0, 1.0, 127.0); float f = (m - 1.0) * 256.0; float b1 = floor(f); f = (f - b1) * 256.0; float b2 = floor(f);
  f = (f - b2) * 256.0; return vec4(s + e, b1, b2, floor(f)) / 255.0; }
void main(){
  vec2 o = floor(gl_FragCoord.xy); float ay = (o.y + 0.5) / aSz.y, by = (o.x + 0.5) / bSz.y; float acc = 0.0;
  for (int t = 0; t < K4; t++) { float kx = (float(t) + 0.5) / aSz.x; acc += dot(texture2D(A, vec2(kx, ay)), texture2D(Bt, vec2(kx, by))); }
  gl_FragColor = enc(acc); }
"""
GL_TEX, GL_RGBA, GL_FLOAT, GL_FB = 0xDE1, 0x1908, 0x1406, 0x8D40


def dec(b):
  """RGBA8 bytes from FSP -> float32 array."""
  b = b.astype(np.int64); e = (b[..., 0] & 127) - 64; m = 1.0 + (b[..., 1] * 65536 + b[..., 2] * 256 + b[..., 3]) / 16777216.0
  v = np.ldexp(m, e) * np.where(b[..., 0] & 128, -1.0, 1.0); v[b[..., 0] == 0] = 0.0; return v.astype(np.float32)


class GL:
  def __init__(s, node, es=2):
    gbm = C.CDLL("libgbm.so.1"); e = C.CDLL("libEGL.so.1"); s.g = g = C.CDLL("libGLESv2.so.2")
    gbm.gbm_create_device.restype = P; e.eglGetProcAddress.restype = P; e.eglInitialize.argtypes = [P, P, P]
    e.eglChooseConfig.argtypes = [P, P, P, C.c_int, P]; e.eglCreateContext.restype = P; e.eglCreateContext.argtypes = [P, P, P, P]; e.eglMakeCurrent.argtypes = [P] * 4
    s.fd = os.open(node, os.O_RDWR | os.O_CLOEXEC); dev = P(gbm.gbm_create_device(s.fd))
    gp = e.eglGetProcAddress(b"eglGetPlatformDisplayEXT"); d = P(C.CFUNCTYPE(P, C.c_uint, P, P)(gp)(0x31D7, dev, None))
    assert d.value and e.eglInitialize(d, None, None), "no EGL"; e.eglBindAPI(0x30A0); cfg = P(); n = C.c_int()
    assert e.eglChooseConfig(d, (C.c_int * 3)(0x3040, 4, 0x3038), C.byref(cfg), 1, C.byref(n)) and n.value
    cx = P(e.eglCreateContext(d, cfg, None, (C.c_int * 3)(0x3098, es, 0x3038))); assert cx.value, f"no GLES {es} context"; s.es = es; assert cx.value and e.eglMakeCurrent(d, None, None, cx)
    g.glGetString.restype = C.c_char_p; s.name = g.glGetString(0x1F01).decode(); s.ext = g.glGetString(0x1F03).decode().split()
    g.glShaderSource.argtypes = [C.c_uint, C.c_int, P, P]; g.glVertexAttribPointer.argtypes = [C.c_uint, C.c_int, C.c_uint, C.c_ubyte, C.c_int, P]
    g.glTexImage2D.argtypes = [C.c_uint] + [C.c_int] * 5 + [C.c_uint] * 2 + [P]; g.glReadPixels.argtypes = [C.c_int] * 4 + [C.c_uint] * 2 + [P]
    g.glGetUniformLocation.argtypes = [C.c_uint, C.c_char_p]; g.glUniform1f.argtypes = [C.c_int, C.c_float]; g.glUniform2f.argtypes = [C.c_int, C.c_float, C.c_float]

  def tex(s, w, h, data=None, byte=False):
    g = s.g; t = C.c_uint(); g.glGenTextures(1, C.byref(t)); g.glBindTexture(GL_TEX, t)
    for a, b in ((0x2800, 0x2600), (0x2801, 0x2600), (0x2802, 0x812F), (0x2803, 0x812F)): g.glTexParameteri(GL_TEX, a, b)
    fmt = GL_RGBA if byte or s.es == 2 else 0x8814   # GLES 3: sized RGBA32F (renderable with EXT_color_buffer_float)
    g.glTexImage2D(GL_TEX, 0, fmt, w, h, 0, GL_RGBA, 0x1401 if byte else GL_FLOAT, None if data is None else data.ctypes.data); return t.value

  def fbo(s, t):
    g = s.g; f = C.c_uint(); g.glGenFramebuffers(1, C.byref(f)); g.glBindFramebuffer(GL_FB, f)
    g.glFramebufferTexture2D(GL_FB, 0x8CE0, GL_TEX, t, 0); return f.value, g.glCheckFramebufferStatus(GL_FB) == 0x8CD5

  def prog(s, fs):
    g = s.g; pr = g.glCreateProgram()
    for k, src in ((0x8B31, VS), (0x8B30, fs)):
      h = g.glCreateShader(k); p = C.c_char_p(src); g.glShaderSource(h, 1, C.byref(p), None); g.glCompileShader(h); ok = C.c_int()
      g.glGetShaderiv(h, 0x8B81, C.byref(ok)); log = C.create_string_buffer(2000); g.glGetShaderInfoLog(h, 2000, None, log); assert ok.value, log.value.decode(); g.glAttachShader(pr, h)
    g.glBindAttribLocation(pr, 0, b"p"); g.glLinkProgram(pr); ok = C.c_int(); g.glGetProgramiv(pr, 0x8B82, C.byref(ok)); assert ok.value, "link"; return pr


def main():
  a = sys.argv[1:]; node = a.pop(0) if a and a[0].startswith("/dev/") else "/dev/dri/renderD128"
  M, N, K = (int(x) for x in a[:3]) if len(a) >= 3 else (1024, 1024, 1024); reps = int(a[3]) if len(a) > 3 else 10
  assert N % 4 == 0 and K % 4 == 0, "N and K must be multiples of 4"
  rng = np.random.default_rng(7); A = rng.standard_normal((M, K), dtype=np.float32); B = rng.standard_normal((K, N), dtype=np.float32)
  mode = os.environ.get("GLC_MODE", "auto"); G = None
  if mode in ("auto", "float"):
    try:
      G = GL(node, 3); g = G.g
      ta = G.tex(K // 4, M, np.ascontiguousarray(A)); tb = G.tex(K // 4, N, np.ascontiguousarray(B.T))
      to = [G.tex(N // 4, M), G.tex(N // 4, M)]; fb = [G.fbo(t) for t in to]
      if not all(ok for _, ok in fb): G = None
    except (AssertionError, OSError):
      G = None
  if G is None:
    return packed(node, A, B, M, N, K, reps)
  K4 = K // 4; KB = next(b for b in (64, 32, 16, 8, 4, 2, 1) if K4 % b == 0)
  pr = G.prog(b"#define KB %d\n" % KB + FS); g.glUseProgram(pr); U = lambda n: g.glGetUniformLocation(pr, n)
  g.glUniform1i(U(b"A"), 0); g.glUniform1i(U(b"Bt"), 1); g.glUniform1i(U(b"Pr"), 2)
  g.glUniform2f(U(b"aSz"), K4, M); g.glUniform2f(U(b"bSz"), K4, N); g.glUniform2f(U(b"oSz"), N // 4, M)
  uk, uf = U(b"k0"), U(b"first")
  q = (C.c_float * 8)(-1, -1, 1, -1, -1, 1, 1, 1); g.glVertexAttribPointer(0, 2, 0x1406, 0, 0, C.cast(q, P)); g.glEnableVertexAttribArray(0)
  g.glViewport(0, 0, N // 4, M); g.glDisable(0x0BD0)
  g.glActiveTexture(0x84C0); g.glBindTexture(GL_TEX, ta); g.glActiveTexture(0x84C1); g.glBindTexture(GL_TEX, tb)

  def run():
    cur = 0
    for i, k0 in enumerate(range(0, K4, KB)):
      dst = 1 - cur if i else 0
      g.glBindFramebuffer(GL_FB, fb[dst][0]); g.glActiveTexture(0x84C2); g.glBindTexture(GL_TEX, to[cur] if i else 0)
      g.glUniform1f(uk, float(k0)); g.glUniform1f(uf, 0.0 if i else 1.0); g.glDrawArrays(5, 0, 4); g.glFlush(); cur = dst
    g.glFinish(); return cur

  run(); T = []
  for _ in range(reps):
    t0 = time.perf_counter(); last = run(); T.append(time.perf_counter() - t0)
  out = np.zeros((M, N), np.float32); g.glBindFramebuffer(GL_FB, fb[last][0]); g.glReadPixels(0, 0, N // 4, M, GL_RGBA, GL_FLOAT, out.ctypes.data)
  err = g.glGetError()
  if err:
    print(f"GLCOMPUTE {G.name}: float readback refused (GL error {hex(err)}), packed readback not built yet"); return 2
  ref = A @ B; rel = float(np.abs(out - ref).max() / np.abs(ref).max()); t = sorted(T)[len(T) // 2]
  gf = 2.0 * M * N * K / t / 1e9; ok = rel < 1e-4
  t0 = time.perf_counter(); A @ B; tc = time.perf_counter() - t0
  print(f"GLCOMPUTE {G.name} {M}x{N}x{K} {t * 1000:.1f} ms {gf:.2f} GFLOPS  maxerr {rel:.2e} vs numpy  {'OK' if ok else 'BAD'}  "
        f"(float RGBA32F, GLES3; numpy on this CPU {2.0 * M * N * K / tc / 1e9:.1f} GFLOPS; KB {KB}, {K4 // KB} passes)")
  return 0 if ok else 1


def packed(node, A, B, M, N, K, reps):
  G = GL(node, 2); g = G.g
  if "GL_OES_texture_float" not in G.ext:
    print(f"GLCOMPUTE {G.name}: no OES_texture_float (float inputs), not supported"); return 2
  K4 = K // 4; ta = G.tex(K4, M, np.ascontiguousarray(A)); tb = G.tex(K4, N, np.ascontiguousarray(B.T))
  to = G.tex(N, M, byte=True); f, ok = G.fbo(to); assert ok, "RGBA8 FBO"
  pr = G.prog(b"#define K4 %d\n" % K4 + FSP); g.glUseProgram(pr); U = lambda n: g.glGetUniformLocation(pr, n)
  g.glUniform1i(U(b"A"), 0); g.glUniform1i(U(b"Bt"), 1); g.glUniform2f(U(b"aSz"), K4, M); g.glUniform2f(U(b"bSz"), K4, N)
  q = (C.c_float * 8)(-1, -1, 1, -1, -1, 1, 1, 1); g.glVertexAttribPointer(0, 2, 0x1406, 0, 0, C.cast(q, P)); g.glEnableVertexAttribArray(0)
  g.glViewport(0, 0, N, M); g.glDisable(0x0BD0); g.glEnable(0x0C11)   # scissor: draw in row bands, short draws (no preemption on Gen5)
  g.glActiveTexture(0x84C0); g.glBindTexture(GL_TEX, ta); g.glActiveTexture(0x84C1); g.glBindTexture(GL_TEX, tb)
  band = max(1, min(M, (1 << 22) // max(1, N * K4)))

  def run():
    for y in range(0, M, band):
      g.glScissor(0, y, N, min(band, M - y)); g.glDrawArrays(5, 0, 4); g.glFlush()
    g.glFinish()

  run(); T = []
  for _ in range(reps):
    t0 = time.perf_counter(); run(); T.append(time.perf_counter() - t0)
  raw = np.zeros((M, N, 4), np.uint8); g.glReadPixels(0, 0, N, M, GL_RGBA, 0x1401, raw.ctypes.data); assert not g.glGetError()
  out = dec(raw); ref = A @ B; rel = float(np.abs(out - ref).max() / np.abs(ref).max()); t = sorted(T)[len(T) // 2]
  gf = 2.0 * M * N * K / t / 1e9; ok = rel < 1e-4
  t0 = time.perf_counter(); A @ B; tc = time.perf_counter() - t0
  print(f"GLCOMPUTE {G.name} {M}x{N}x{K} {t * 1000:.1f} ms {gf:.2f} GFLOPS  maxerr {rel:.2e} vs numpy  {'OK' if ok else 'BAD'}  "
        f"(packed RGBA8, GLES2; numpy on this CPU {2.0 * M * N * K / tc / 1e9:.1f} GFLOPS; {-(-M // band)} draws)")
  return 0 if ok else 1


if __name__ == "__main__":
  sys.exit(main())
