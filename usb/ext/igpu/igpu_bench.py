#!/usr/bin/env python3
# igpu_bench.py: what an old Intel iGPU still computes with no Vulkan, no OpenCL, no X (Dan 12/09, E6410 Ironlake Gen5:
# "MINI mu-tiny capability test ... driver side step for direct gpu access"). EGL on a GBM device opened straight on the
# DRM render node (same path as mu_demo_gl.py), OpenGL ES 2, fragment shaders into an offscreen framebuffer:
#   ALU    shader math: N fused multiply-adds per pixel on vec4, GFLOPS from GPU time (glFinish), result checked vs numpy
#   FILL   fill rate: trivial shader, Mpixel/s
#   TEX    texture reads: 8 taps per pixel from a 1024x1024 RGBA8 texture, Gtexel/s
#   DEC    hardware video decode (VA-API) if vainfo is on the box: the profiles it lists
# One summary line starts with PLAY| (the text menu shows it); the full report goes to <kit>/reports/<host>.igpu.txt.
#   doas python3 igpu_bench.py [--gpu intel|nvidia|amd|auto] [--size 1024] [--iters 64]
import ctypes as C, os, sys, time, socket, subprocess
import numpy as np
A = sys.argv[1:]
def opt(k, d=None): return A[A.index(k) + 1] if k in A and A.index(k) + 1 < len(A) else d
GPU = opt("--gpu", "auto"); N = int(opt("--size", 1024)); K = int(opt("--iters", 64))
KIT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
VEN = {"0x10de": "nvidia", "0x8086": "intel", "0x1002": "amd"}
nodes = [(VEN.get(open(f"/sys/class/drm/{n}/device/vendor").read().strip(), "?"), "/dev/dri/" + n)
         for n in sorted(os.listdir("/sys/class/drm")) if n.startswith("renderD")]
if not nodes: sys.exit("PLAY|IGPU no DRM render node")
pick = nodes[0] if GPU == "auto" else next((x for x in nodes if x[0] == GPU), None) or sys.exit(f"PLAY|IGPU no {GPU} node in {nodes}")

gbm = C.CDLL("libgbm.so.1"); egl = C.CDLL("libEGL.so.1"); gl = C.CDLL("libGLESv2.so.2"); P = C.c_void_p
gbm.gbm_create_device.restype = P; gbm.gbm_create_device.argtypes = [C.c_int]
egl.eglGetProcAddress.restype = P; egl.eglGetProcAddress.argtypes = [C.c_char_p]
egl.eglGetDisplay.restype = P; egl.eglGetDisplay.argtypes = [P]
egl.eglInitialize.argtypes = [P, C.POINTER(C.c_int), C.POINTER(C.c_int)]
egl.eglChooseConfig.argtypes = [P, C.POINTER(C.c_int), C.POINTER(P), C.c_int, C.POINTER(C.c_int)]
egl.eglCreateContext.restype = P; egl.eglCreateContext.argtypes = [P, P, P, C.POINTER(C.c_int)]
egl.eglMakeCurrent.argtypes = [P, P, P, P]
dev = gbm.gbm_create_device(os.open(pick[1], os.O_RDWR))
gpd = egl.eglGetProcAddress(b"eglGetPlatformDisplayEXT")
dpy = C.CFUNCTYPE(P, C.c_uint, P, P)(gpd)(0x31D7, dev, None) if gpd else egl.eglGetDisplay(dev)
if not dpy or not egl.eglInitialize(dpy, None, None): sys.exit("PLAY|IGPU eglInitialize failed")
egl.eglBindAPI(0x30A0); cfg = P(); n = C.c_int()
egl.eglChooseConfig(dpy, (C.c_int * 3)(0x3040, 4, 0x3038), C.byref(cfg), 1, C.byref(n))
ctx = egl.eglCreateContext(dpy, cfg, None, (C.c_int * 3)(0x3098, 2, 0x3038))
if not ctx or not egl.eglMakeCurrent(dpy, None, None, ctx): sys.exit("PLAY|IGPU no surfaceless GLES2 context")
gl.glGetString.restype = C.c_char_p
gl.glTexImage2D.argtypes = [C.c_uint, C.c_int, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint, C.c_uint, P]
gl.glReadPixels.argtypes = [C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint, C.c_uint, P]
REN = (gl.glGetString(0x1F01) or b"?").decode(); VER = (gl.glGetString(0x1F02) or b"?").decode()
EXT = (gl.glGetString(0x1F03) or b"").decode().split()

def shader(kind, src):
    s = gl.glCreateShader(kind); b = C.c_char_p(src.encode()); gl.glShaderSource(s, 1, C.byref(b), None); gl.glCompileShader(s)
    ok = C.c_int(); gl.glGetShaderiv(s, 0x8B81, C.byref(ok))
    if not ok.value: log = C.create_string_buffer(4096); gl.glGetShaderInfoLog(s, 4096, None, log); sys.exit("PLAY|IGPU shader: " + log.value.decode()[:200])
    return s
def program(fs):
    p = gl.glCreateProgram(); gl.glAttachShader(p, shader(0x8B31, "attribute vec2 aP; void main(){ gl_Position = vec4(aP, 0.0, 1.0); }"))
    gl.glAttachShader(p, shader(0x8B30, fs)); gl.glBindAttribLocation(p, 0, b"aP"); gl.glLinkProgram(p); return p
def tex(w, h, data=None):
    t = C.c_uint(); gl.glGenTextures(1, C.byref(t)); gl.glBindTexture(0x0DE1, t)
    for k, v in ((0x2801, 0x2600), (0x2800, 0x2600), (0x2802, 0x812F), (0x2803, 0x812F)): gl.glTexParameteri(0x0DE1, k, v)
    gl.glTexImage2D(0x0DE1, 0, 0x1908, w, h, 0, 0x1908, 0x1401, data.ctypes.data if data is not None else None); return t
# offscreen N x N RGBA8 target
target = tex(N, N); fbo = C.c_uint(); gl.glGenFramebuffers(1, C.byref(fbo)); gl.glBindFramebuffer(0x8D40, fbo)
gl.glFramebufferTexture2D(0x8D40, 0x8CE0, 0x0DE1, target, 0)
if gl.glCheckFramebufferStatus(0x8D40) != 0x8CD5: sys.exit("PLAY|IGPU framebuffer incomplete")
gl.glViewport(0, 0, N, N)
quad = (C.c_float * 12)(-1, -1, 1, -1, -1, 1, -1, 1, 1, -1, 1, 1)
gl.glEnableVertexAttribArray(0); gl.glVertexAttribPointer(0, 2, 0x1406, 0, 0, quad)
gl.glGetUniformLocation.argtypes = [C.c_uint, C.c_char_p]; gl.glUniform1f.argtypes = [C.c_int, C.c_float]
def run(p, passes, setup=lambda: None):
    gl.glUseProgram(p); setup(); gl.glDrawArrays(4, 0, 6); gl.glFinish()      # warm-up (shader compile happens here)
    t = time.perf_counter()
    for _ in range(passes): gl.glDrawArrays(4, 0, 6)
    gl.glFinish(); return (time.perf_counter() - t) / passes

# ALU: v = v * a + b, K times, vec4 -> 8 flops per iteration per pixel. a, b from uniforms so nothing folds at compile time.
ALU = f"""precision highp float; uniform float uA, uB;
void main(){{ vec4 v = vec4(gl_FragCoord.xy / {N}.0, 0.25, 0.5);
  for (int i = 0; i < {K}; i++) v = v * uA + uB;
  gl_FragColor = fract(v); }}"""
pa = program(ALU); la, lb = gl.glGetUniformLocation(pa, b"uA"), gl.glGetUniformLocation(pa, b"uB")
ua, ub = 0.9990, 0.0007
def set_ab(): gl.glUniform1f(la, ua); gl.glUniform1f(lb, ub)
passes = 20; t_alu = run(pa, passes, set_ab)
gflops = N * N * K * 8 / t_alu / 1e9
# check one pass against numpy (float32, same recurrence, fract, 8-bit store)
out = np.zeros((N, N, 4), np.uint8); gl.glReadPixels(0, 0, N, N, 0x1908, 0x1401, out.ctypes.data)
y, x = np.mgrid[0:N, 0:N].astype(np.float32); v = np.stack([(x + .5) / N, (y + .5) / N, np.full_like(x, .25), np.full_like(x, .5)], -1)
for _ in range(K): v = v * np.float32(ua) + np.float32(ub)
ref = np.round((v - np.floor(v)) * 255); err = float(np.abs(out.astype(np.float32) - ref).mean())
alu_ok = err < 2.0

# FILL: one constant colour per pixel
pf = program("precision mediump float; uniform float uA; void main(){ gl_FragColor = vec4(uA, 0.5, 0.25, 1.0); }")
t_fill = run(pf, 100, lambda: gl.glUniform1f(gl.glGetUniformLocation(pf, b"uA"), 0.3)); mpix = N * N / t_fill / 1e6

# TEX: 8 taps from a 1024x1024 texture
src = (np.random.default_rng(1).integers(0, 255, (1024, 1024, 4))).astype(np.uint8); t_src = tex(1024, 1024, src)
gl.glBindFramebuffer(0x8D40, fbo); gl.glFramebufferTexture2D(0x8D40, 0x8CE0, 0x0DE1, target, 0)
pt = program(f"""precision mediump float; uniform sampler2D uT;
void main(){{ vec2 p = gl_FragCoord.xy / {N}.0; vec4 s = vec4(0.0);
  for (int i = 0; i < 8; i++) s += texture2D(uT, p + vec2(float(i) * 0.0123, float(i) * 0.0071));
  gl_FragColor = s * 0.125; }}""")
def set_t(): gl.glActiveTexture(0x84C0); gl.glBindTexture(0x0DE1, t_src); gl.glUniform1i(gl.glGetUniformLocation(pt, b"uT"), 0)
t_tex = run(pt, 50, set_t); gtex = N * N * 8 / t_tex / 1e9

# DEC: hardware decode profiles (VA-API), when vainfo is installed
dec = "vainfo not on this stick"
try:
    r = subprocess.run(["vainfo", "--display", "drm", "--device", pick[1]], capture_output=True, text=True, timeout=20).stdout
    prof = sorted({l.split(":")[0].strip().replace("VAProfile", "") for l in r.splitlines() if "VAEntrypointVLD" in l})
    enc = sorted({l.split(":")[0].strip().replace("VAProfile", "") for l in r.splitlines() if "EncSlice" in l})
    dec = ("decode " + " ".join(prof) if prof else "no decode profiles") + ("; encode " + " ".join(enc) if enc else "; no encode")
except (OSError, subprocess.TimeoutExpired): pass

host = socket.gethostname()
rep = [f"host       {host}", f"gpu node   {pick[1]} ({pick[0]})", f"renderer   {REN}", f"GLES       {VER}",
       f"extensions {len(EXT)}; float textures {'yes' if 'GL_OES_texture_float' in EXT else 'no'}; half float {'yes' if 'GL_OES_texture_half_float' in EXT else 'no'}",
       f"ALU        {gflops:.2f} GFLOPS ({N}x{N} px, {K} vec4 FMA/px, {t_alu * 1e3:.2f} ms/pass); check vs numpy: {'OK' if alu_ok else 'MISMATCH'} (mean err {err:.2f}/255)",
       f"FILL       {mpix:.0f} Mpixel/s", f"TEX        {gtex:.2f} Gtexel/s (8 taps/px, RGBA8 1024^2)", f"DEC        {dec}"]
os.makedirs(f"{KIT}/reports", exist_ok=True)
with open(f"{KIT}/reports/{host}.igpu.txt", "w") as f: f.write(time.strftime("%F %T") + "\n" + "\n".join(rep) + "\n")
print("\n".join(rep))
print(f"PLAY|IGPU {REN.split('(')[0].strip()[:28]}: {gflops:.1f} GFLOPS {'OK' if alu_ok else 'BAD'}, {mpix:.0f} Mpix/s, {gtex:.2f} Gtex/s")
