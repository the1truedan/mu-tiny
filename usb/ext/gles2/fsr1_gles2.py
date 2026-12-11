#!/usr/bin/env python3
"""fsr1_gles2.py: FSR 1 (EASU + RCAS) as two GLES2 fragment passes, offscreen (EGL on a render node + GBM, no window
system). For GPUs with OpenGL but no Vulkan device (Ironlake, Sandy Bridge, TeraScale, pre-Kepler). Step 1 of
ext/gles2/PLAN.md (Dan 12/11 "build the GLES2 path, turn on the gpu").

Port of AMD FidelityFX FSR 1 (ffx_fsr1.h, MIT), 32-bit path. GLSL ES 1.00 has no bit casts, so the header's
bit-trick reciprocals (APrxLoRcpF1, APrxLoRsqF1, APrxMedRcpF1) come in two flavours:
  PRX=1  emulated with log2/exp2 on the IEEE bit pattern (follows the header; default)
  PRX=0  exact 1/x and inversesqrt
textureGather is replaced by 12 nearest fetches (clamp to edge), the same texels the gather path reads.

  python3 fsr1_gles2.py /dev/dri/renderD128 in.raw 1280 720 1920 1080 [outdir] [reps]
in.raw: RGBA8, rows top first. Writes outdir/easu_WxH.raw and outdir/fsr1_WxH.raw (RGBA8, rows top first) and
prints "GLES2_FSR1 <renderer> wxh->WxH easu X ms rcas Y ms total Z ms (median of N) prx P".
"""
import ctypes as C, os, sys, time
P = C.c_void_p

VS = b"attribute vec2 p; void main(){ gl_Position = vec4(p, 0.0, 1.0); }"

COMMON = b"""precision highp float;
#if PRX
float f2u(float x){ if (x <= 0.0) return 0.0; float e = floor(log2(x)); float m = x * exp2(-e);
  if (m >= 2.0) { m *= 0.5; e += 1.0; } if (m < 1.0) { m *= 2.0; e -= 1.0; } return (e + 127.0) * 8388608.0 + (m - 1.0) * 8388608.0; }
float u2f(float u){ float e = floor(u / 8388608.0); float m = u - e * 8388608.0; return exp2(e - 127.0) * (1.0 + m / 8388608.0); }
float rcpLo(float a){ return u2f(2129690299.0 - f2u(a)); }                                   // 0x7ef07ebb
float rsqLo(float a){ return u2f(1597275508.0 - floor(f2u(a) * 0.5)); }                      // 0x5f347d74
float rcpMed(float a){ float b = u2f(2129764351.0 - f2u(a)); return b * (-b * a + 2.0); }    // 0x7ef19fff
#else
float rcpLo(float a){ return 1.0 / max(a, 1e-30); }
float rsqLo(float a){ return inversesqrt(a); }
float rcpMed(float a){ return 1.0 / a; }
#endif
uniform sampler2D t; uniform vec2 isz;
vec3 T(vec2 p){ return texture2D(t, (p + 0.5) / isz).rgb; }
float L(vec3 c){ return c.b * 0.5 + (c.r * 0.5 + c.g); }
"""

EASU = COMMON + b"""uniform vec4 c0;   // xy: input/output scale, zw: 0.5*scale-0.5
void setF(inout vec2 dir, inout float len, float w, float lA, float lB, float lC, float lD, float lE){
  float dc = lD - lC, cb = lC - lB; float lenX = rcpLo(max(abs(dc), abs(cb))); float dirX = lD - lB;
  dir.x += dirX * w; lenX = clamp(abs(dirX) * lenX, 0.0, 1.0); lenX *= lenX; len += lenX * w;
  float ec = lE - lC, ca = lC - lA; float lenY = rcpLo(max(abs(ec), abs(ca))); float dirY = lE - lA;
  dir.y += dirY * w; lenY = clamp(abs(dirY) * lenY, 0.0, 1.0); lenY *= lenY; len += lenY * w; }
void tap(inout vec3 aC, inout float aW, vec2 off, vec2 dir, vec2 len, float lob, float clp, vec3 c){
  vec2 v = vec2(off.x * dir.x + off.y * dir.y, off.x * (-dir.y) + off.y * dir.x) * len;
  float d2 = min(v.x * v.x + v.y * v.y, clp); float wB = 0.4 * d2 - 1.0; float wA = lob * d2 - 1.0;
  wB *= wB; wA *= wA; wB = 1.5625 * wB - 0.5625; float w = wB * wA; aC += c * w; aW += w; }
void main(){
  vec2 ip = floor(gl_FragCoord.xy); vec2 pp = ip * c0.xy + c0.zw; vec2 fp = floor(pp); pp -= fp;
  vec3 b = T(fp + vec2(0.0, -1.0)), c = T(fp + vec2(1.0, -1.0));
  vec3 e = T(fp + vec2(-1.0, 0.0)), f = T(fp), g = T(fp + vec2(1.0, 0.0)), h = T(fp + vec2(2.0, 0.0));
  vec3 i = T(fp + vec2(-1.0, 1.0)), j = T(fp + vec2(0.0, 1.0)), k = T(fp + vec2(1.0, 1.0)), l = T(fp + vec2(2.0, 1.0));
  vec3 n = T(fp + vec2(0.0, 2.0)), o = T(fp + vec2(1.0, 2.0));
  float bL = L(b), cL = L(c), eL = L(e), fL = L(f), gL = L(g), hL = L(h), iL = L(i), jL = L(j), kL = L(k), lL = L(l), nL = L(n), oL = L(o);
  vec2 dir = vec2(0.0); float len = 0.0;
  setF(dir, len, (1.0 - pp.x) * (1.0 - pp.y), bL, eL, fL, gL, jL);
  setF(dir, len, pp.x * (1.0 - pp.y), cL, fL, gL, hL, kL);
  setF(dir, len, (1.0 - pp.x) * pp.y, fL, iL, jL, kL, nL);
  setF(dir, len, pp.x * pp.y, gL, jL, kL, lL, oL);
  vec2 dir2 = dir * dir; float dirR = dir2.x + dir2.y; bool zro = dirR < 1.0 / 32768.0;
  dirR = zro ? 1.0 : rsqLo(dirR); dir.x = zro ? 1.0 : dir.x; dir *= dirR;
  len = len * 0.5; len *= len;
  float stretch = (dir.x * dir.x + dir.y * dir.y) * rcpLo(max(abs(dir.x), abs(dir.y)));
  vec2 len2 = vec2(1.0 + (stretch - 1.0) * len, 1.0 - 0.5 * len);
  float lob = 0.5 + ((1.0 / 4.0 - 0.04) - 0.5) * len; float clp = rcpLo(lob);
  vec3 mn4 = min(min(min(f, g), j), k), mx4 = max(max(max(f, g), j), k);
  vec3 aC = vec3(0.0); float aW = 0.0;
  tap(aC, aW, vec2(0.0, -1.0) - pp, dir, len2, lob, clp, b); tap(aC, aW, vec2(1.0, -1.0) - pp, dir, len2, lob, clp, c);
  tap(aC, aW, vec2(-1.0, 1.0) - pp, dir, len2, lob, clp, i); tap(aC, aW, vec2(0.0, 1.0) - pp, dir, len2, lob, clp, j);
  tap(aC, aW, vec2(0.0, 0.0) - pp, dir, len2, lob, clp, f); tap(aC, aW, vec2(-1.0, 0.0) - pp, dir, len2, lob, clp, e);
  tap(aC, aW, vec2(1.0, 1.0) - pp, dir, len2, lob, clp, k); tap(aC, aW, vec2(2.0, 1.0) - pp, dir, len2, lob, clp, l);
  tap(aC, aW, vec2(2.0, 0.0) - pp, dir, len2, lob, clp, h); tap(aC, aW, vec2(1.0, 0.0) - pp, dir, len2, lob, clp, g);
  tap(aC, aW, vec2(1.0, 2.0) - pp, dir, len2, lob, clp, o); tap(aC, aW, vec2(0.0, 2.0) - pp, dir, len2, lob, clp, n);
  gl_FragColor = vec4(min(mx4, max(mn4, aC * (1.0 / aW))), 1.0); }
"""

RCAS = COMMON + b"""uniform float sharp;   // exp2(-sharpness stops), fsrvk uses 0.2
void main(){
  vec2 ip = floor(gl_FragCoord.xy);
  vec3 b = T(ip + vec2(0.0, -1.0)), d = T(ip + vec2(-1.0, 0.0)), e = T(ip), f = T(ip + vec2(1.0, 0.0)), h = T(ip + vec2(0.0, 1.0));
  vec3 mn4 = min(min(min(b, d), f), h), mx4 = max(max(max(b, d), f), h);
  // The header divides by 4*mx4 and by 4*mn4-4; at 0 that is NaN, which the Vulkan max() then drops. Do the same here.
  vec3 okMin = step(1e-30, mx4), okMax = step(mn4, vec3(0.99999994));
  vec3 hitMin = min(mn4, e) / max(4.0 * mx4, 1e-30);
  vec3 hitMax = (1.0 - max(mx4, e)) / min(4.0 * mn4 - 4.0, -1e-30);
  vec3 lobe3 = mix(mix(vec3(-1e30), hitMax, okMax), mix(-hitMin, max(-hitMin, hitMax), okMax), okMin);
  float lobe = max(-(0.25 - 1.0 / 16.0), min(max(max(lobe3.r, lobe3.g), lobe3.b), 0.0)) * sharp;
  float rcpL = rcpMed(4.0 * lobe + 1.0);
  gl_FragColor = vec4((lobe * (b + d + h + f) + e) * rcpL, 1.0); }
"""


class FsrGL:
  def __init__(s, node, w, h, W, H, prx=True):
    gbm = C.CDLL("libgbm.so.1"); e = C.CDLL("libEGL.so.1"); s.gl = g = C.CDLL("libGLESv2.so.2"); s.w, s.h, s.W, s.H = w, h, W, H
    gbm.gbm_create_device.restype = P; e.eglGetProcAddress.restype = P; e.eglInitialize.argtypes = [P, P, P]
    e.eglChooseConfig.argtypes = [P, P, P, C.c_int, P]; e.eglCreateContext.restype = P; e.eglCreateContext.argtypes = [P, P, P, P]; e.eglMakeCurrent.argtypes = [P] * 4
    s.fd = os.open(node, os.O_RDWR | os.O_CLOEXEC); dev = P(gbm.gbm_create_device(s.fd))
    gp = e.eglGetProcAddress(b"eglGetPlatformDisplayEXT"); d = P(C.CFUNCTYPE(P, C.c_uint, P, P)(gp)(0x31D7, dev, None))
    s.gbm, s.e, s.dev, s.d = gbm, e, dev, d   # kept for kms.py (scanout buffers on the same GBM device + EGL display)
    assert d.value and e.eglInitialize(d, None, None), "no EGL"; e.eglBindAPI(0x30A0); cfg = P(); n = C.c_int()
    assert e.eglChooseConfig(d, (C.c_int * 3)(0x3040, 4, 0x3038), C.byref(cfg), 1, C.byref(n)) and n.value
    cx = P(e.eglCreateContext(d, cfg, None, (C.c_int * 3)(0x3098, 2, 0x3038))); assert cx.value and e.eglMakeCurrent(d, None, None, cx)
    g.glGetString.restype = C.c_char_p; s.name = g.glGetString(0x1F01).decode()
    g.glShaderSource.argtypes = [C.c_uint, C.c_int, P, P]; g.glVertexAttribPointer.argtypes = [C.c_uint, C.c_int, C.c_uint, C.c_ubyte, C.c_int, P]
    g.glTexImage2D.argtypes = [C.c_uint] + [C.c_int] * 5 + [C.c_uint] * 2 + [P]; g.glTexSubImage2D.argtypes = [C.c_uint] + [C.c_int] * 5 + [C.c_uint] * 2 + [P]
    g.glReadPixels.argtypes = [C.c_int] * 4 + [C.c_uint] * 2 + [P]; g.glGetUniformLocation.argtypes = [C.c_uint, C.c_char_p]
    g.glUniform1f.argtypes = [C.c_int, C.c_float]; g.glUniform2f.argtypes = [C.c_int, C.c_float, C.c_float]; g.glUniform4f.argtypes = [C.c_int] + [C.c_float] * 4
    hdr = b"#define PRX %d\n" % int(prx)
    s.pe, s.pr = s.prog(hdr + EASU), s.prog(hdr + RCAS)
    t = (C.c_uint * 3)(); g.glGenTextures(3, t); s.t = list(t)
    for tex, (tw, th) in zip(s.t, ((w, h), (W, H), (W, H))):
      g.glBindTexture(0xDE1, tex); [g.glTexParameteri(0xDE1, a, b) for a, b in ((0x2800, 0x2600), (0x2801, 0x2600), (0x2802, 0x812F), (0x2803, 0x812F))]
      g.glTexImage2D(0xDE1, 0, 0x1908, tw, th, 0, 0x1908, 0x1401, None)
    f = (C.c_uint * 2)(); g.glGenFramebuffers(2, f); s.f = list(f)
    for fb, tex in zip(s.f, s.t[1:]):
      g.glBindFramebuffer(0x8D40, fb); g.glFramebufferTexture2D(0x8D40, 0x8CE0, 0xDE1, tex, 0); assert g.glCheckFramebufferStatus(0x8D40) == 0x8CD5, "FBO"
    s.q = (C.c_float * 8)(-1, -1, 1, -1, -1, 1, 1, 1); g.glVertexAttribPointer(0, 2, 0x1406, 0, 0, C.cast(s.q, P)); g.glEnableVertexAttribArray(0)
    sx, sy = w / W, h / H   # FsrEasuCon with viewport = input size
    g.glUseProgram(s.pe); g.glUniform4f(g.glGetUniformLocation(s.pe, b"c0"), sx, sy, 0.5 * sx - 0.5, 0.5 * sy - 0.5)
    g.glUniform2f(g.glGetUniformLocation(s.pe, b"isz"), w, h); g.glUniform1i(g.glGetUniformLocation(s.pe, b"t"), 0)
    g.glUseProgram(s.pr); g.glUniform2f(g.glGetUniformLocation(s.pr, b"isz"), W, H); g.glUniform1i(g.glGetUniformLocation(s.pr, b"t"), 0)
    g.glUniform1f(g.glGetUniformLocation(s.pr, b"sharp"), 2.0 ** -0.2)
    g.glViewport(0, 0, W, H); g.glDisable(0x0BD0)   # GL_DITHER off: keep 8-bit stores exact

  def prog(s, fs):
    g = s.gl; pr = g.glCreateProgram()
    for k, src in ((0x8B31, VS), (0x8B30, fs)):
      h = g.glCreateShader(k); p = C.c_char_p(src); g.glShaderSource(h, 1, C.byref(p), None); g.glCompileShader(h); ok = C.c_int()
      g.glGetShaderiv(h, 0x8B81, C.byref(ok)); log = C.create_string_buffer(2000); g.glGetShaderInfoLog(h, 2000, None, log); assert ok.value, log.value.decode(); g.glAttachShader(pr, h)
    g.glBindAttribLocation(pr, 0, b"p"); g.glLinkProgram(pr); ok = C.c_int(); g.glGetProgramiv(pr, 0x8B82, C.byref(ok))
    log = C.create_string_buffer(2000); g.glGetProgramInfoLog(pr, 2000, None, log); assert ok.value, log.value.decode(); return pr

  def upload(s, rgba):
    g = s.gl; g.glBindTexture(0xDE1, s.t[0]); g.glTexSubImage2D(0xDE1, 0, 0, 0, s.w, s.h, 0x1908, 0x1401, rgba)

  def run(s, sync_between=True):   # returns (easu ms, rcas ms) when synced between passes
    g = s.gl; t0 = time.perf_counter()
    g.glBindFramebuffer(0x8D40, s.f[0]); g.glUseProgram(s.pe); g.glBindTexture(0xDE1, s.t[0]); g.glDrawArrays(5, 0, 4)
    if sync_between: g.glFinish()
    t1 = time.perf_counter()
    g.glBindFramebuffer(0x8D40, s.f[1]); g.glUseProgram(s.pr); g.glBindTexture(0xDE1, s.t[1]); g.glDrawArrays(5, 0, 4); g.glFinish()
    t2 = time.perf_counter(); return 1000 * (t1 - t0), 1000 * (t2 - t1)

  def run_easu(s):   # EASU only (no RCAS sharpen), result in FBO 0
    g = s.gl; g.glBindFramebuffer(0x8D40, s.f[0]); g.glUseProgram(s.pe); g.glBindTexture(0xDE1, s.t[0]); g.glDrawArrays(5, 0, 4); g.glFinish()

  def read(s, which):
    g = s.gl; buf = C.create_string_buffer(s.W * s.H * 4); g.glBindFramebuffer(0x8D40, s.f[which]); g.glReadPixels(0, 0, s.W, s.H, 0x1908, 0x1401, buf)
    err = g.glGetError(); assert not err, hex(err); return buf.raw


if __name__ == "__main__":
  node, src = sys.argv[1], sys.argv[2]; w, h, W, H = map(int, sys.argv[3:7]); out = sys.argv[7] if len(sys.argv) > 7 else "."
  reps = int(sys.argv[8]) if len(sys.argv) > 8 else 30; prx = os.environ.get("PRX", "1") == "1"
  data = open(src, "rb").read(); assert len(data) == w * h * 4, "input size"
  G = FsrGL(node, w, h, W, H, prx); G.upload(data); E, R, T = [], [], []
  for i in range(reps):
    a, b = G.run(True); E.append(a); R.append(b)
  for i in range(reps):
    a, b = G.run(False); T.append(a + b)
  med = lambda v: sorted(v[len(v) // 5:])[len(v[len(v) // 5:]) // 2]
  os.makedirs(out, exist_ok=True)
  open(f"{out}/easu_{W}x{H}.raw", "wb").write(G.read(0)); open(f"{out}/fsr1_{W}x{H}.raw", "wb").write(G.read(1))
  print(f"GLES2_FSR1 {G.name} {w}x{h}->{W}x{H} easu {med(E):.2f} ms rcas {med(R):.2f} ms total {med(T):.2f} ms (median of {reps - reps // 5}) prx {int(prx)}")
