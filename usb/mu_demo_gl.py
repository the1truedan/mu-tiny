#!/usr/bin/env python3
# mu_demo_gl.py: the M.U.T.I.N.Y. crack intro rendered on the GPU (Dan 11/30 "want gpu tested, not cpu ... SHIFT D").
# No X, no Wayland, no NVIDIA driver: EGL on a GBM device opened straight on a DRM render node (nouveau, i915, amdgpu),
# OpenGL ES 2, one fragment shader draws every pixel at the panel's full resolution:
#   ray-traced CD-R (real 3D tilt into the slot, specular sheen), ray-marched solid µ cube (the µ glyph on every face),
#   light rays, copper bars, sine scroller, then the card's own name on a 3D slab that shatters into falling shards,
#   all ordered-dithered down to the 16-colour C64-style palette.
# The frame is read back and written to /dev/fb0, so the GPU that renders need not be the one driving the panel
# (the Asus: the GT 745M renders, the Intel iGPU shows it). Same original SID-style tune as mu_intro.py, via aplay.
# Timing (GPU draw+finish, readback, fps) goes to <usb>/mu/reports/<hostname>.demo.txt.
#   doas python3 mu_demo_gl.py [--gpu auto|nvidia|intel|amd] [--seconds 22] [--mute] [--loops N] [--png out.png --at T] [--record > frames.bgra]
import ctypes as C, os, sys, time, signal, subprocess, socket
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
A = sys.argv[1:]
def opt(k, d=None): return A[A.index(k) + 1] if k in A and A.index(k) + 1 < len(A) else d
GPU = opt("--gpu", "auto"); SECS = float(opt("--seconds", 32)); LOOPS = int(opt("--loops", 1)); MUTE = "--mute" in A; PNG = opt("--png"); REC = "--record" in A; FSR = "--fsr" in A
sys.argv = [sys.argv[0], "--mute"]                 # mu_intro parses argv at import; we only borrow its font/label/tune
import mu_intro as I

# ---------------- pick the render node
VEN = {"0x10de": "nvidia", "0x8086": "intel", "0x1002": "amd"}
nodes = []
for n in sorted(os.listdir("/sys/class/drm")):
    if n.startswith("renderD"):
        v = open(f"/sys/class/drm/{n}/device/vendor").read().strip(); nodes.append((VEN.get(v, v), "/dev/dri/" + n))
if not nodes: sys.exit("mu_demo_gl: no DRM render node")
if GPU == "auto": pick = next((x for x in nodes if x[0] in ("nvidia", "amd")), nodes[0])
else: pick = next((x for x in nodes if x[0] == GPU), None) or sys.exit(f"mu_demo_gl: no {GPU} render node in {nodes}")

# ---------------- EGL on GBM, surfaceless, GLES2
gbm = C.CDLL("libgbm.so.1"); egl = C.CDLL("libEGL.so.1"); gl = C.CDLL("libGLESv2.so.2")
P = C.c_void_p
gbm.gbm_create_device.restype = P; gbm.gbm_create_device.argtypes = [C.c_int]
egl.eglGetProcAddress.restype = P; egl.eglGetProcAddress.argtypes = [C.c_char_p]
egl.eglGetDisplay.restype = P; egl.eglGetDisplay.argtypes = [P]
egl.eglInitialize.argtypes = [P, C.POINTER(C.c_int), C.POINTER(C.c_int)]
egl.eglBindAPI.argtypes = [C.c_uint]
egl.eglChooseConfig.argtypes = [P, C.POINTER(C.c_int), C.POINTER(P), C.c_int, C.POINTER(C.c_int)]
egl.eglCreateContext.restype = P; egl.eglCreateContext.argtypes = [P, P, P, C.POINTER(C.c_int)]
egl.eglMakeCurrent.argtypes = [P, P, P, P]
fd = os.open(pick[1], os.O_RDWR); dev = gbm.gbm_create_device(fd)
gpd = egl.eglGetProcAddress(b"eglGetPlatformDisplayEXT")
if gpd: dpy = C.CFUNCTYPE(P, C.c_uint, P, P)(gpd)(0x31D7, dev, None)          # EGL_PLATFORM_GBM_KHR
else: dpy = egl.eglGetDisplay(dev)
maj, mnr = C.c_int(), C.c_int()
if not dpy or not egl.eglInitialize(dpy, C.byref(maj), C.byref(mnr)): sys.exit("mu_demo_gl: eglInitialize failed")
egl.eglBindAPI(0x30A0)
cfg = P(); ncfg = C.c_int()
attr = (C.c_int * 5)(0x3040, 4, 0x3033, 0, 0x3038)                         # RENDERABLE_TYPE=ES2, SURFACE_TYPE=0
if not egl.eglChooseConfig(dpy, attr, C.byref(cfg), 1, C.byref(ncfg)) or ncfg.value < 1:
    attr = (C.c_int * 3)(0x3040, 4, 0x3038); egl.eglChooseConfig(dpy, attr, C.byref(cfg), 1, C.byref(ncfg))
ctx = egl.eglCreateContext(dpy, cfg, None, (C.c_int * 3)(0x3098, 2, 0x3038))
if not ctx or not egl.eglMakeCurrent(dpy, None, None, ctx): sys.exit("mu_demo_gl: no surfaceless GLES2 context")
gl.glGetString.restype = C.c_char_p
RENDERER = (gl.glGetString(0x1F01) or b"?").decode(); VERSION = (gl.glGetString(0x1F02) or b"?").decode()

# ---------------- target size = the panel (fb0), render at full resolution
if REC: FW, FH, STRIDE = 960, 540, 960 * 4                  # --record: raw BGRA frames on stdout, fixed 30 fps steps
elif FSR: FW, FH, STRIDE = 480, 270, 480 * 4                 # --fsr: native 480x270 frames to fsr/fsrvk, which fills the panel
elif PNG: FW, FH, STRIDE = 1920, 1080, 1920 * 4
else:
    g = "/sys/class/graphics/fb0/"
    FW, FH = map(int, open(g + "virtual_size").read().split(",")); STRIDE = int(open(g + "stride").read())
    if int(open(g + "bits_per_pixel").read()) != 32: sys.exit("mu_demo_gl: fb0 is not 32 bpp")
S = max(1, min(FW // 480, FH // 270)); OX, OY = (FW - 480 * S) // 2, (FH - 270 * S) // 2

VS = b"attribute vec2 aP; void main(){ gl_Position = vec4(aP, 0.0, 1.0); }"
FS = r"""
precision highp float;
uniform float uT, uS, uFontN, uLabR, uMu, uNameLen; uniform vec2 uOff, uTextWH;
uniform sampler2D uFont, uText, uLabel; uniform vec3 uPal[16];
vec3 pal(float i){ vec3 c = vec3(0.0); for (int k = 0; k < 16; k++) { if (abs(float(k) - i) < 0.5) c = uPal[k]; } return c; }
float b2(vec2 a){ a = floor(a); return fract(dot(a, vec2(0.5, a.y * 0.75))); }
float bayer(vec2 a){ return b2(0.5 * a) * 0.25 + b2(a); }
vec3 quant(vec3 c, vec2 p){ c += (bayer(p) - 0.5) * 0.22; float bd = 1e9; vec3 best = c;
  for (int k = 0; k < 16; k++) { vec3 d = uPal[k] - c; float e = dot(d, d); if (e < bd) { bd = e; best = uPal[k]; } } return best; }
float hash(float n){ return fract(sin(n) * 43758.5453); }
float glyph(float ch, vec2 q){ return texture2D(uFont, vec2((ch * 8.0 + floor(q.x) + 0.5) / (uFontN * 8.0), (floor(q.y) + 0.5) / 8.0)).r; }
float txt(float row, vec2 p, vec2 org, float sc, float maxc){
  vec2 q = (p - org) / sc; if (q.x < 0.0 || q.y < 0.0 || q.y >= 8.0 || q.x >= maxc * 8.0) return 0.0;
  float ci = floor(q.x / 8.0); if (ci >= uTextWH.x) return 0.0;
  float ch = floor(texture2D(uText, vec2((ci + 0.5) / uTextWH.x, (row + 0.5) / uTextWH.y)).r * 255.0 + 0.5);
  return glyph(ch, vec2(mod(q.x, 8.0), q.y)); }
float digits(vec2 p, vec2 org, float n){
  vec2 q = p - org; if (q.x < 0.0 || q.y < 0.0 || q.y >= 8.0 || q.x >= 24.0) return 0.0;
  float ci = floor(q.x / 8.0); float pw = pow(10.0, 2.0 - ci); if (ci < 2.0 && n < pw) return 0.0;
  return glyph(16.0 + floor(mod(n / pw, 10.0)), vec2(mod(q.x, 8.0), q.y)); }
float sheen(float i){ i = mod(i, 16.0);
  if (i < 1.0) return 15.0; if (i < 2.0) return 1.0; if (i < 3.0) return 15.0; if (i < 4.0) return 12.0; if (i < 5.0) return 15.0;
  if (i < 6.0) return 3.0; if (i < 7.0) return 14.0; if (i < 8.0) return 4.0; if (i < 9.0) return 10.0; if (i < 10.0) return 7.0;
  if (i < 11.0) return 13.0; if (i < 12.0) return 15.0; if (i < 13.0) return 1.0; if (i < 14.0) return 15.0; if (i < 15.0) return 12.0; return 15.0; }
float warm(float i){ i = mod(i, 11.0);
  if (i < 1.0) return 7.0; if (i < 2.0) return 1.0; if (i < 3.0) return 13.0; if (i < 4.0) return 3.0; if (i < 5.0) return 1.0;
  if (i < 6.0) return 7.0; if (i < 7.0) return 8.0; if (i < 8.0) return 10.0; if (i < 9.0) return 4.0; if (i < 10.0) return 10.0; return 8.0; }
float copper(float i){ i = mod(i, 7.0);
  if (i < 1.0) return 6.0; if (i < 2.0) return 14.0; if (i < 3.0) return 3.0; if (i < 4.0) return 1.0; if (i < 5.0) return 3.0; if (i < 6.0) return 14.0; return 6.0; }
vec4 disc(vec2 p, float tilt, float ang, float yoff, float clipY){
  if (p.y >= clipY) return vec4(0.0);
  vec2 sp = (p - vec2(240.0, 112.0)) / 160.0; vec3 rd = normalize(vec3(sp.x, -sp.y, -1.0));
  vec3 D = vec3(0.0, -yoff, -2.2); vec3 n = vec3(0.0, sin(tilt), cos(tilt));
  float dn = dot(rd, n); if (abs(dn) < 1e-4) return vec4(0.0);
  float th = dot(D, n) / dn; if (th < 0.0) return vec4(0.0);
  vec3 l = rd * th - D; vec2 uv = vec2(l.x, dot(l, vec3(0.0, cos(tilt), -sin(tilt))));
  vec2 dv = uv / 0.9 * uLabR; dv.y = -dv.y; float r = length(dv);
  if (r >= uLabR || r < 9.0) return vec4(0.0);
  float a = atan(dv.y, dv.x); vec3 col;
  if (r < 22.0) col = pal(15.0); else if (r < 24.0) col = pal(12.0);
  else { col = pal(sheen(floor((a * 2.0 - ang * 0.6) / 6.2831853 * 16.0 + r / 22.0)));
         vec3 L = normalize(vec3(-0.4, 0.6, 0.7)); col = mix(col, vec3(1.0), pow(max(0.0, dot(reflect(rd, n), L)), 18.0) * 0.8); }
  if (r >= uLabR - 1.5) col = pal(12.0);
  float c = cos(-ang), s = sin(-ang); vec2 lp = vec2(dv.x * c - dv.y * s, dv.x * s + dv.y * c) + uLabR;
  float li = floor(texture2D(uLabel, (floor(lp) + 0.5) / (2.0 * uLabR)).r * 255.0 + 0.5);
  if (li < 254.0) col = pal(li);
  return vec4(col, 1.0); }
float sdBox(vec3 q, float b){ vec3 d = abs(q) - vec3(b); return length(max(d, 0.0)) + min(max(d.x, max(d.y, d.z)), 0.0); }
vec4 cube(vec2 p, float u){
  vec2 c = vec2(240.0, 64.0); if (length(p - c) > 70.0) return vec4(0.0);
  float b = 0.3 + 0.2 * min(1.0, u / 0.8); float A = u * 1.44, B = u * 2.08;
  mat3 rx = mat3(1.0, 0.0, 0.0, 0.0, cos(A), sin(A), 0.0, -sin(A), cos(A));
  mat3 ry = mat3(cos(B), 0.0, -sin(B), 0.0, 1.0, 0.0, sin(B), 0.0, cos(B)); mat3 R = ry * rx;
  vec3 ro = vec3(0.0, 0.0, 3.0); vec2 sp = (p - c) / 150.0; vec3 rd = normalize(vec3(sp.x, -sp.y, -1.0));
  float t = 0.0, hit = 0.0;
  for (int i = 0; i < 48; i++) { float d = sdBox(R * (ro + rd * t), b); if (d < 0.001) { hit = 1.0; break; } t += d; if (t > 6.0) break; }
  if (hit < 0.5) return vec4(0.0);
  vec3 q = R * (ro + rd * t); vec3 aq = abs(q); vec3 nl; vec2 fuv;
  if (aq.x > aq.y && aq.x > aq.z) { nl = vec3(sign(q.x), 0.0, 0.0); fuv = q.zy; }
  else if (aq.y > aq.z) { nl = vec3(0.0, sign(q.y), 0.0); fuv = q.xz; }
  else { nl = vec3(0.0, 0.0, sign(q.z)); fuv = q.xy; }
  vec3 nw = nl * R; vec3 L = normalize(vec3(-0.5, 0.7, 0.8));
  float dif = max(0.0, dot(nw, L)); float spc = pow(max(0.0, dot(reflect(rd, nw), L)), 24.0);
  vec2 g = (fuv / b * 0.5 + 0.5) * 8.0; g.y = 8.0 - g.y; float mu = 0.0;
  if (g.x >= 0.0 && g.x < 8.0 && g.y >= 0.0 && g.y < 8.0) mu = glyph(uMu, g);
  vec3 base = mix(vec3(0.45, 0.4, 0.85), vec3(0.45, 0.95, 1.0), mu);
  return vec4(base * (0.25 + 0.85 * dif) + vec3(spc), 1.0); }
mat3 rotAx(vec3 k, float a){ k = normalize(k); float c = cos(a), s = sin(a), o = 1.0 - c;
  return mat3(c + k.x * k.x * o, k.y * k.x * o + k.z * s, k.z * k.x * o - k.y * s,
              k.x * k.y * o - k.z * s, c + k.y * k.y * o, k.z * k.y * o + k.x * s,
              k.x * k.z * o + k.y * s, k.y * k.z * o - k.x * s, c + k.z * k.z * o); }
vec4 roast(vec2 p, float u){          // the card's name on a 3D slab of 8x3 tiles; at u=3 the tiles fly apart and fall
  vec2 sp = (p - vec2(240.0, 110.0)) / 300.0; vec3 rd = normalize(vec3(sp.x, -sp.y, -1.0)); vec3 ro = vec3(0.0, 0.0, 4.0);
  mat3 Rs = rotAx(vec3(0.15, 1.0, 0.0), max(0.0, 1.0 - u) * 6.2832 + 0.5 * sin(u * 2.4));
  float e = max(0.0, u - 3.0);   // spins in once, then sways to face the camera
  float best = 1e9, hit = 0.0; vec3 bc = vec3(0.0); vec3 L = normalize(vec3(-0.4, 0.6, 0.8)); float x0 = -uNameLen * 0.072;
  for (int i = 0; i < 24; i++) { float fi = float(i); float cx = mod(fi, 8.0), ry = floor(fi / 8.0);
    vec3 lc = vec3(-1.05 + cx * 0.3, 0.2 - ry * 0.2, 0.0); vec3 cen = Rs * lc; mat3 M = Rs;
    if (e > 0.0) {
      vec3 v = vec3((hash(fi * 3.1) - 0.5) * 3.0 + lc.x * 1.2, hash(fi * 5.7) * 2.5 + 0.5, (hash(fi * 7.3) - 0.5) * 2.0 + 1.0);
      cen += v * e + vec3(0.0, -4.9 * e * e, 0.0);
      M = rotAx(vec3(hash(fi * 1.3) - 0.5, hash(fi * 2.9) - 0.5, hash(fi * 4.1) - 0.5), e * (3.0 + hash(fi) * 6.0)) * Rs; }
    vec3 n = M * vec3(0.0, 0.0, 1.0); float dn = dot(rd, n); if (abs(dn) < 1e-4) continue;
    float th = dot(cen - ro, n) / dn; if (th < 0.0 || th >= best) continue;
    vec3 lp = (ro + rd * th - cen) * M; if (abs(lp.x) > 0.148 || abs(lp.y) > 0.098) continue;
    best = th; hit = 1.0; vec2 su = lc.xy + lp.xy;
    float tx = (su.x - x0) / 0.144 * 8.0, ty = (0.072 - su.y) / 0.144 * 8.0, ink = 0.0;
    if (tx >= 0.0 && ty >= 0.0 && ty < 8.0) { float ci = floor(tx / 8.0);
      if (ci < uNameLen) { float ch = floor(texture2D(uText, vec2((ci + 0.5) / uTextWH.x, 10.5 / uTextWH.y)).r * 255.0 + 0.5);
        ink = glyph(ch, vec2(mod(tx, 8.0), ty)); } }
    vec3 base = dn < 0.0 ? vec3(0.45, 0.85, 0.4) : vec3(0.25, 0.5, 0.25);
    bc = mix(base, vec3(0.05), ink) * (0.3 + 0.7 * abs(dot(n, L))) + vec3(pow(max(0.0, dot(reflect(rd, n), L)), 20.0)) * 0.6; }
  return vec4(bc, hit); }
void main(){
  vec2 p = floor((gl_FragCoord.xy - uOff) / uS);
  if (p.x < 0.0 || p.y < 0.0 || p.x >= 480.0 || p.y >= 270.0) { gl_FragColor = vec4(0.0, 0.0, 0.0, 1.0); return; }
  float t = uT; bool inner = p.x >= 40.0 && p.x < 440.0 && p.y >= 15.0 && p.y < 255.0;
  vec3 col = inner ? pal(6.0) : pal(14.0);
  if (t < 3.0) {
    vec2 o = vec2(48.0, 23.0); float on = txt(0.0, p, o + vec2(24.0, 0.0), 1.0, 99.0) + txt(1.0, p, o + vec2(24.0, 9.0), 1.0, 99.0);
    on += txt(2.0, p, o + vec2(0.0, 27.0), 1.0, 99.0);
    float n = max(0.0, floor((t - 0.6) * 9.0)); on += txt(3.0, p, o + vec2(0.0, 36.0), 1.0, n);
    if (mod(floor(t * 3.0), 2.0) < 1.0 && p.x >= o.x + n * 8.0 && p.x < o.x + n * 8.0 + 8.0 && p.y >= o.y + 36.0 && p.y < o.y + 44.0) on = 1.0;
    if (t > 2.0) on += txt(4.0, p, o + vec2(0.0, 54.0), 1.0, 99.0) + txt(5.0, p, o + vec2(0.0, 63.0), 1.0, 99.0);
    if (on > 0.5) col = pal(14.0);
    if (t > 2.2 && !inner) col = pal(floor(hash(floor(p.y / 3.0) + floor(t * 50.0) * 37.0) * 16.0));
  } else if (t < 9.0) {
    float u = t - 3.0; vec4 d = disc(p, 0.0, u * 7.0, 0.0, 1e4); if (d.a > 0.5) col = quant(d.rgb, p);
    float pr = min(1.0, u / 5.5);
    if (p.y >= 205.0 && p.y < 215.0 && p.x >= 79.0 && p.x < 401.0) { col = pal(1.0);
      if (p.y >= 206.0 && p.y < 214.0 && p.x >= 80.0 && p.x < 400.0) { col = pal(0.0); if (p.x < 80.0 + 320.0 * pr) col = pal(warm(floor((p.x - 80.0) / 4.0) + floor(t * 20.0))); } }
    if (txt(8.0, p, vec2(176.0, 219.0), 1.0, 99.0) + digits(p, vec2(248.0, 219.0), floor(pr * 100.0)) > 0.5) col = pal(1.0);
    if (!inner) col = pal(floor(hash(floor(p.y / 2.0) + floor(t * 50.0) * 37.0) * 16.0));
  } else if (t < 12.0) {
    float u = t - 9.0; float slot = 205.0;
    if (u < 2.1) { vec4 d = disc(p, min(1.3, u * 1.2), 42.0 + u * 9.0, max(0.0, u - 0.9) * 1.1, slot - 2.0); if (d.a > 0.5) col = quant(d.rgb, p); }
    if (u > 1.6 && inner && p.y < slot - 2.0) {
      float k = min(1.0, (u - 1.6) / 0.8); vec2 dd = p - vec2(240.0, slot); float a = atan(dd.x, -dd.y);
      float ray = smoothstep(0.6, 1.0, cos(a * 14.0 + t * 2.0)) * step(abs(a), 1.1) * (1.0 - smoothstep(150.0 * k, 170.0 * k + 0.01, length(dd)));
      if (ray > 0.0) { float ri = mod(floor(a * 14.0 / 6.2831853 + 0.5) + floor(t * 12.0), 4.0);
        vec3 rc = ri < 1.0 ? pal(1.0) : (ri < 2.0 ? pal(7.0) : (ri < 3.0 ? pal(3.0) : pal(13.0))); col = quant(mix(col, rc, ray), p); } }
    if (p.y >= slot - 2.0 && p.y < slot + 3.0 && p.x >= 130.0 && p.x < 350.0) col = pal(0.0);
    if (p.y == slot - 3.0 && p.x >= 130.0 && p.x < 350.0) col = pal(12.0);
  } else if (t < 22.0) {
    float u = t - 12.0;
    if (inner && p.y < 150.0) { for (int i = 0; i < 14; i++) { float fi = float(i);
      float y = floor(112.0 + 18.0 * sin(u * 2.2 + fi * 0.45)) + fi; if (p.y >= y && p.y < y + 2.0) col = pal(copper(fi)); } }
    vec4 cb = cube(p, u); if (cb.a > 0.5) col = quant(cb.rgb, p);
    if (txt(6.0, p, vec2(144.0, 100.0), 4.0, 99.0) > 0.5) col = pal(warm(floor((p.y - 100.0) / 2.0) + floor(u * 15.0)));
    if (inner && p.y >= 200.0) { col = pal(0.0); if (p.y == 200.0 || p.y == 254.0) col = pal(12.0);
      float yo = 222.0 + floor(10.0 * sin(p.x / 36.0 + u * 3.0));
      vec2 sp2 = vec2(mod(p.x - 40.0 + floor(u * 90.0), uTextWH.x * 16.0), p.y - yo);
      if (txt(7.0, sp2, vec2(0.0), 2.0, 9999.0) > 0.5) col = pal(warm(floor(p.x / 6.0) + floor(u * 12.0))); }
  } else {                                                    // 5: the hardware gets roasted
    float u = t - 22.0; vec2 pp = p;
    if (u > 3.0 && u < 3.6) pp += floor(vec2(hash(floor(t * 40.0)) - 0.5, hash(floor(t * 40.0) + 7.0) - 0.5) * 10.0);
    col = inner ? pal(0.0) : pal(14.0);
    if (u < 3.0 && txt(12.0, p, vec2(168.0, 40.0), 1.0, 99.0) > 0.5) col = pal(13.0);
    vec4 r = roast(pp, u); if (r.a > 0.5) col = quant(r.rgb, p);
    if (u > 3.0 && u < 3.12) col = pal(1.0);
    if (u > 3.4 && txt(11.0, p, vec2(60.0, 180.0), 3.0, 99.0) > 0.5) col = pal(warm(floor(p.x / 5.0) + floor(u * 14.0)));
  }
  if (txt(9.0, p, vec2(4.0, 4.0), 1.0, 99.0) > 0.5) col = pal(1.0);
  gl_FragColor = vec4(col.b, col.g, col.r, 1.0);
}
"""

def check(sh, kind):
    ok = C.c_int(); gl.glGetShaderiv(sh, 0x8B81, C.byref(ok))
    if not ok.value:
        log = C.create_string_buffer(8192); gl.glGetShaderInfoLog(sh, 8192, None, log)
        sys.exit(f"mu_demo_gl: {kind} shader failed on {RENDERER}:\n{log.value.decode(errors='replace')[:1500]}")
gl.glCreateShader.restype = C.c_uint; gl.glCreateProgram.restype = C.c_uint
gl.glShaderSource.argtypes = [C.c_uint, C.c_int, C.POINTER(C.c_char_p), P]
gl.glGetUniformLocation.argtypes = [C.c_uint, C.c_char_p]; gl.glGetAttribLocation.argtypes = [C.c_uint, C.c_char_p]
gl.glUniform1f.argtypes = [C.c_int, C.c_float]; gl.glUniform2f.argtypes = [C.c_int, C.c_float, C.c_float]
gl.glUniform1i.argtypes = [C.c_int, C.c_int]; gl.glUniform3fv.argtypes = [C.c_int, C.c_int, P]
gl.glTexImage2D.argtypes = [C.c_uint, C.c_int, C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint, C.c_uint, P]
gl.glReadPixels.argtypes = [C.c_int, C.c_int, C.c_int, C.c_int, C.c_uint, C.c_uint, P]
gl.glVertexAttribPointer.argtypes = [C.c_uint, C.c_int, C.c_uint, C.c_ubyte, C.c_int, P]
prog = gl.glCreateProgram()
for kind, src in ((0x8B31, VS), (0x8B30, FS.encode())):
    sh = gl.glCreateShader(kind); s = C.c_char_p(src); gl.glShaderSource(sh, 1, C.byref(s), None); gl.glCompileShader(sh)
    check(sh, "vertex" if kind == 0x8B31 else "fragment"); gl.glAttachShader(prog, sh)
gl.glLinkProgram(prog); ok = C.c_int(); gl.glGetProgramiv(prog, 0x8B82, C.byref(ok))
if not ok.value: sys.exit("mu_demo_gl: link failed")
gl.glUseProgram(prog)
U = lambda n: gl.glGetUniformLocation(prog, n.encode())

# ---------------- textures: font atlas, text rows, CD label
CHARS = [chr(c) for c in range(32, 127)] + ["µ", "¬", "·", "█"]
ix = lambda ch: CHARS.index(ch) if ch in CHARS else (CHARS.index(ch.upper()) if ch.upper() in CHARS else CHARS.index("?"))
atlas = np.zeros((8, 8 * len(CHARS)), np.uint8)
for i, ch in enumerate(CHARS): atlas[:, i * 8:(i + 1) * 8] = I.glyph(ch) * 255
host = socket.gethostname(); RESULT = "PWNED"
try:
    for ln in open(f"{HERE}/reports/{host}.txt"):
        if ln.startswith("RESULT "): RESULT = ln[7:].strip()
except OSError: pass
gtag = RENDERER.upper()[:40]
NAME = pick[0].upper()
try:                                                      # the card's own product name for the roast, e.g. GEFORCE GT 745M
    import shlex
    slot = os.path.basename(os.path.realpath(f"/sys/class/drm/{os.path.basename(pick[1])}/device"))
    f = shlex.split(subprocess.run(["lspci", "-mm", "-s", slot], capture_output=True, text=True).stdout)
    dname = f[3] if len(f) > 3 else ""; NAME = (dname[dname.find("[") + 1:dname.rfind("]")] if "[" in dname else dname or NAME).upper()
except Exception: pass
NAME = NAME[:15]
ROWS = ["**** M.U.T.I.N.Y. V0.1 ****", "µ'S ¬ Q'B'N'R  NET E8", "READY.", 'LOAD"µ",8,1', "SEARCHING FOR µ", "LOADING",
        "µ-TINY", "     *** M.U.T.I.N.Y. V0.1 ***   RENDERED ON THE GPU: " + gtag + "   NO PROPRIETARY DRIVER   ...   " + RESULT +
        "   ...   MOTHBALLED UNITS TURNED INTO NETWORKED YIELD   ...   ALL YOUR HARDWARE ARE BELONG TO US   ...   "
        "GREETINGS TO EVERY OLD LAPTOP IN THE CLOSET   ...   ", "LOADING     %", "GPU: " + gtag, NAME, "BOOM.  ROASTED.", "HARDWARE DETECTED:"]
TW = max(map(len, ROWS)); textimg = np.zeros((len(ROWS), TW), np.uint8)
for r, s in enumerate(ROWS): textimg[r, :len(s)] = [ix(c) for c in s]
gl.glPixelStorei(0x0CF5, 1); gl.glPixelStorei(0x0D05, 1)
def tex(unit, arr):
    t = C.c_uint(); gl.glGenTextures(1, C.byref(t)); gl.glActiveTexture(0x84C0 + unit); gl.glBindTexture(0x0DE1, t)
    for k, v in ((0x2801, 0x2600), (0x2800, 0x2600), (0x2802, 0x812F), (0x2803, 0x812F)): gl.glTexParameteri(0x0DE1, k, v)
    a = np.ascontiguousarray(arr, np.uint8)
    gl.glTexImage2D(0x0DE1, 0, 0x1909, a.shape[1], a.shape[0], 0, 0x1909, 0x1401, a.ctypes.data_as(P))
    return a
_keep = [tex(0, atlas), tex(1, textimg), tex(2, I.LABEL)]
gl.glUniform1i(U("uFont"), 0); gl.glUniform1i(U("uText"), 1); gl.glUniform1i(U("uLabel"), 2)
gl.glUniform1f(U("uFontN"), len(CHARS)); gl.glUniform2f(U("uTextWH"), TW, len(ROWS))
gl.glUniform1f(U("uNameLen"), len(NAME)); gl.glUniform1f(U("uLabR"), I.R); gl.glUniform1f(U("uMu"), CHARS.index("µ"))
gl.glUniform1f(U("uS"), S); gl.glUniform2f(U("uOff"), OX, OY)
palf = np.ascontiguousarray(I.PAL.astype(np.float32) / 255); gl.glUniform3fv(U("uPal[0]"), 16, palf.ctypes.data_as(P))

# ---------------- framebuffer object at panel size
fbo, rt = C.c_uint(), C.c_uint()
gl.glGenTextures(1, C.byref(rt)); gl.glActiveTexture(0x84C0 + 3); gl.glBindTexture(0x0DE1, rt)
gl.glTexImage2D(0x0DE1, 0, 0x1908, FW, FH, 0, 0x1908, 0x1401, None)
gl.glGenFramebuffers(1, C.byref(fbo)); gl.glBindFramebuffer(0x8D40, fbo)
gl.glFramebufferTexture2D(0x8D40, 0x8CE0, 0x0DE1, rt, 0)
if gl.glCheckFramebufferStatus(0x8D40) != 0x8CD5: sys.exit("mu_demo_gl: framebuffer incomplete")
gl.glViewport(0, 0, FW, FH)
quad = np.array([-1, -1, 1, -1, -1, 1, 1, 1], np.float32)
loc = gl.glGetAttribLocation(prog, b"aP"); gl.glEnableVertexAttribArray(loc)
gl.glVertexAttribPointer(loc, 2, 0x1406, 0, 0, quad.ctypes.data_as(P))
buf = np.empty((FH, FW, 4), np.uint8); uT = U("uT")
def render(t): gl.glUniform1f(uT, t); gl.glDrawArrays(5, 0, 4); gl.glFinish()

if PNG:                                                   # one frame to a PNG, no panel needed: for checking a GPU
    import zlib, struct
    at = float(opt("--at", 14)); render(at); gl.glReadPixels(0, 0, FW, FH, 0x1908, 0x1401, buf.ctypes.data_as(P))
    small = np.ascontiguousarray(buf[::S, ::S, [2, 1, 0]])
    raw = b"".join(b"\0" + small[y].tobytes() for y in range(small.shape[0]))
    ch = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    open(PNG, "wb").write(b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", small.shape[1], small.shape[0], 8, 2, 0, 0, 0)) +
                          ch(b"IDAT", zlib.compress(raw, 6)) + ch(b"IEND", b""))
    print(f"mu_demo_gl: {RENDERER} ({pick[0]}) frame t={at} -> {PNG}"); sys.exit(0)

if REC:                                                   # e.g. | ffmpeg -f rawvideo -pix_fmt bgra -s 960x540 -r 30 -i - ...
    out = sys.stdout.buffer
    for i in range(int(SECS * 30)):
        render(i / 30.0); gl.glReadPixels(0, 0, FW, FH, 0x1908, 0x1401, buf.ctypes.data_as(P)); out.write(buf.data)
    out.flush(); sys.exit(0)

if FSR:                                                   # FSR 3.1 frame generation at 480x270, then FSR 1 to the panel's full size
    K = f"{HERE}/fsr"; pw, ph = map(int, open("/sys/class/graphics/fb0/virtual_size").read().split(","))
    k = min(pw / 480, ph / 270); W, H = int(480 * k) // 2 * 2, int(270 * k) // 2 * 2
    hz = float(opt("--hz", 30 if W * H <= 1440 * 810 else 22))
    if not (os.path.exists(f"{K}/fsrvk") and pick[0] == "nvidia"): sys.exit("mu_demo_gl: no FSR kit for this GPU")
    env = dict(os.environ, VK_DRIVER_FILES="/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json", LD_LIBRARY_PATH=K, SPV=f"{K}/spv", XDG_RUNTIME_DIR="/tmp")
    log = open("/tmp/mu_fsr.log", "w")
    v = subprocess.Popen([f"{K}/fsrvk", "NVK", "/tmp", "live", "480", "270", str(W), str(H), str(hz)], stdin=subprocess.PIPE, stdout=log, stderr=subprocess.STDOUT, env=env)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0)); player = None
    tty = open("/dev/tty1", "w") if os.path.exists("/dev/tty1") else None
    if tty: tty.write("\033[?25l"); tty.flush()
    try:
        render(0.0); gl.glReadPixels(0, 0, FW, FH, 0x1908, 0x1401, buf.ctypes.data_as(P)); v.stdin.write(buf.data); v.stdin.flush()
        for _ in range(60):                               # shaders compile first; start the clock and the tune when frames flow
            if v.poll() is not None: raise OSError("fsrvk stopped")
            v.stdin.write(buf.data); v.stdin.flush()
            if _ >= 3: break
        if not MUTE:
            wav = "/tmp/mu_intro.wav"; I.tune(wav, SECS)
            os.system("amixer -q sset Master 85% unmute 2>/dev/null; amixer -q sset Speaker 100% unmute 2>/dev/null; amixer -q sset PCM 100% unmute 2>/dev/null")
            try: player = subprocess.Popen(["sh", "-c", f"for i in $(seq {LOOPS}); do aplay -q {wav}; done"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except OSError: player = None
        t0 = time.time(); n = 0
        while True:
            t = time.time() - t0
            if t >= SECS * LOOPS: break
            render(t % SECS); gl.glReadPixels(0, 0, FW, FH, 0x1908, 0x1401, buf.ctypes.data_as(P)); v.stdin.write(buf.data); v.stdin.flush(); n += 1
            left = t0 + n / hz - time.time()
            if left > 0: time.sleep(left)
    except OSError: pass
    finally:
        try: v.stdin.close()
        except OSError: pass
        try: v.wait(5)
        except subprocess.TimeoutExpired: v.kill()
        if player: player.terminate()
        if tty: tty.write("\033[?25h"); tty.flush()
        os.system("chvt 2 2>/dev/null; chvt 1 2>/dev/null")
        got = [x for x in open("/tmp/mu_fsr.log") if x.startswith("LIVE")]
        line = f"{time.strftime('%F %T')} DEMO FSR {RENDERER} " + (got[-1].strip() if got else "NO FSR RESULT, see /tmp/mu_fsr.log")
        print(line)
        try: open(f"{HERE}/reports/{host}.demo.txt", "a").write(line + "\n")
        except OSError: pass
    sys.exit(0 if got else 3)

# ---------------- run
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
player = None
if not MUTE:
    wav = "/tmp/mu_intro.wav"; I.tune(wav, SECS)
    os.system("amixer -q sset Master 85% unmute 2>/dev/null; amixer -q sset Speaker 100% unmute 2>/dev/null; amixer -q sset PCM 100% unmute 2>/dev/null")
    try: player = subprocess.Popen(["sh", "-c", f"for i in $(seq {LOOPS}); do aplay -q {wav}; done"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError: player = None
tty = open("/dev/tty1", "w") if os.path.exists("/dev/tty1") else None
if tty: tty.write("\033[?25l"); tty.flush()
fb = open("/dev/fb0", "r+b"); frames = 0; td = tr = tw = 0.0; t0 = time.time()
try:
    while True:
        t = time.time() - t0
        if t >= SECS * LOOPS: break
        a = time.time(); render(t % SECS); b = time.time()
        gl.glReadPixels(0, 0, FW, FH, 0x1908, 0x1401, buf.ctypes.data_as(P)); c = time.time()
        if STRIDE == FW * 4: fb.seek(0); fb.write(buf.data)
        else:
            for y in range(FH): fb.seek(y * STRIDE); fb.write(buf[y].tobytes())
        fb.flush(); d = time.time(); frames += 1; td += b - a; tr += c - b; tw += d - c
finally:
    el = time.time() - t0
    try: fb.seek(0); fb.write(b"\0" * (STRIDE * FH)); fb.flush()
    except Exception: pass
    if player: player.terminate()
    if tty: tty.write("\033[?25h"); tty.flush()
    os.system("chvt 2 2>/dev/null; chvt 1 2>/dev/null")    # kernel redraws tty1's text (the PWNED screen) from its buffer
    if frames:
        line = (f"{time.strftime('%F %T')} DEMO GPU {pick[0]} '{RENDERER}' ({VERSION}) {FW}x{FH}: {frames} frames in {el:.1f} s = "
                f"{frames / el:.1f} fps; per frame draw {td / frames * 1e3:.1f} ms, readback {tr / frames * 1e3:.1f} ms, panel {tw / frames * 1e3:.1f} ms")
        print(line)
        try: os.makedirs(f"{HERE}/reports", exist_ok=True); open(f"{HERE}/reports/{host}.demo.txt", "a").write(line + "\n")
        except OSError: pass
