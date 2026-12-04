#!/usr/bin/env python3
# mu_bye.py: the µ power button sequence (Dan 12/03).
#   1 glitch freeze: the DEK menu (or whatever owns the screen) is SIGSTOPped mid-frame and stays frozen behind
#   2 fill: µ boxes cascade and bounce like the Solitaire win, as long as it takes to cover the screen in yellow trails
#   3 melt: Doom-style column melt that bleeds into psychedelic colour ("bleep")
#   4 GPU wave: a GLES2 shader on the DRM render node waves the whole screen, hue spinning, then fades it out ("blop")
#   5 blackout ("bloop"), then power cycle (reboot)
# Silent when headphones are plugged in (ALSA "Headphone Jack" = on). A second press during the show powers off at once.
# Any error: power cycle anyway (the button must always work). --test: run the show, then resume the menu, no reboot.
import ctypes as C, math, mmap, os, random, struct, subprocess, sys, time
LOCK = "/tmp/mu_bye.lock"
TEST = "--test" in sys.argv
def sh(c): return subprocess.run(c, shell=True, capture_output=True, text=True).stdout
def log(*a): print(f"{time.time() - T00:6.2f}", *a, flush=True)
T00 = time.time()
def end():
    if TEST:
        sh("for p in $(pidof fsrvk mpv); do kill -CONT $p; done; [ -f /tmp/mu_dek.pid ] && kill -CONT $(cat /tmp/mu_dek.pid)")
        os.remove(LOCK); sys.exit(0)
    os.sync(); os.execv("/sbin/reboot", ["reboot"])
if os.path.exists(LOCK) and not TEST:
    os.sync(); os.execv("/sbin/poweroff", ["poweroff"])
open(LOCK, "w").write(str(os.getpid()))

def gpu_wave(src, secs, blip):
    """Full-screen wave on the GPU: src (H,W,3 BGR uint8) -> fb, hue spin, fades to black over the last third."""
    VEN = {"0x10de": "nvidia", "0x8086": "intel", "0x1002": "amd"}; nodes = []
    for n in sorted(os.listdir("/sys/class/drm")):
        if n.startswith("renderD"): nodes.append((VEN.get(open(f"/sys/class/drm/{n}/device/vendor").read().strip(), "?"), "/dev/dri/" + n))
    pick = next((x for x in nodes if x[0] in ("nvidia", "amd")), nodes[0])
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
    a, b = C.c_int(), C.c_int(); egl.eglInitialize(dpy, C.byref(a), C.byref(b)); egl.eglBindAPI(0x30A0)
    cfg = P(); nc = C.c_int(); egl.eglChooseConfig(dpy, (C.c_int * 5)(0x3040, 4, 0x3033, 0, 0x3038), C.byref(cfg), 1, C.byref(nc))
    ctx = egl.eglCreateContext(dpy, cfg, None, (C.c_int * 3)(0x3098, 2, 0x3038))
    if not ctx or not egl.eglMakeCurrent(dpy, None, None, ctx): raise RuntimeError("no GLES2 context")
    H, W = src.shape[:2]
    def shader(kind, s):
        o = gl.glCreateShader(kind); src_p = C.c_char_p(s); gl.glShaderSource(o, 1, C.byref(src_p), None); gl.glCompileShader(o); return o
    VS = b"attribute vec2 aP; void main(){ gl_Position = vec4(aP, 0.0, 1.0); }"
    FS = b"""precision highp float; uniform sampler2D uImg; uniform vec2 uRes; uniform float uT, uD;
    vec3 hue(vec3 c, float a){ const vec3 k = vec3(0.57735); float ca = cos(a); return c * ca + cross(k, c) * sin(a) + k * dot(k, c) * (1.0 - ca); }
    void main(){ vec2 uv = gl_FragCoord.xy / uRes; float p = uT / uD; float amp = 0.012 + 0.07 * p;
      uv.x += amp * sin(uv.y * 18.0 + uT * 7.0) + 0.5 * amp * sin(uv.y * 41.0 - uT * 11.0);
      uv.y += amp * sin(uv.x * 14.0 + uT * 5.0);
      vec3 c = texture2D(uImg, fract(uv)).rgb; c = hue(c, uT * 4.0 + uv.y * 6.0);
      c *= 1.0 - smoothstep(0.62, 1.0, p); gl_FragColor = vec4(c, 1.0); }"""
    prog = gl.glCreateProgram(); gl.glAttachShader(prog, shader(0x8B31, VS)); gl.glAttachShader(prog, shader(0x8B30, FS))
    gl.glBindAttribLocation(prog, 0, b"aP"); gl.glLinkProgram(prog); gl.glUseProgram(prog)
    tex = C.c_uint(); gl.glGenTextures(1, C.byref(tex)); gl.glBindTexture(0x0DE1, tex)
    for pname, val in ((0x2801, 0x2601), (0x2800, 0x2601), (0x2802, 0x812F), (0x2803, 0x812F)): gl.glTexParameteri(0x0DE1, pname, val)
    import numpy as np
    rgba = np.empty((H, W, 4), np.uint8); rgba[:, :, :3] = src; rgba[:, :, 3] = 255     # BGRA bytes in, BGRA bytes out: no swizzle needed
    gl.glPixelStorei(0x0CF5, 1); gl.glTexImage2D(0x0DE1, 0, 0x1908, W, H, 0, 0x1908, 0x1401, rgba.ctypes.data_as(P))
    out = C.c_uint(); gl.glGenTextures(1, C.byref(out)); gl.glBindTexture(0x0DE1, out)
    gl.glTexImage2D(0x0DE1, 0, 0x1908, W, H, 0, 0x1908, 0x1401, None)
    fbo = C.c_uint(); gl.glGenFramebuffers(1, C.byref(fbo)); gl.glBindFramebuffer(0x8D40, fbo)
    gl.glFramebufferTexture2D(0x8D40, 0x8CE0, 0x0DE1, out, 0); gl.glBindTexture(0x0DE1, tex)
    quad = (C.c_float * 8)(-1, -1, 1, -1, -1, 1, 1, 1); gl.glVertexAttribPointer(0, 2, 0x1406, 0, 0, quad); gl.glEnableVertexAttribArray(0)
    gl.glUniform1i(gl.glGetUniformLocation(prog, b"uImg"), 0)
    gl.glUniform2f.argtypes = [C.c_int, C.c_float, C.c_float]; gl.glUniform1f.argtypes = [C.c_int, C.c_float]
    gl.glUniform2f(gl.glGetUniformLocation(prog, b"uRes"), W, H); gl.glUniform1f(gl.glGetUniformLocation(prog, b"uD"), secs)
    uT = gl.glGetUniformLocation(prog, b"uT"); gl.glViewport(0, 0, W, H)
    buf = np.empty((H, W, 4), np.uint8); t0 = time.time(); n = 0; blipped = False
    while (u := time.time() - t0) < secs:
        gl.glUniform1f(uT, u); gl.glDrawArrays(5, 0, 4); gl.glReadPixels(0, 0, W, H, 0x1908, 0x1401, buf.ctypes.data_as(P))
        yield buf[:, :, :3]; n += 1
    log(f"gpu wave {pick[0]} {n} frames {n / secs:.1f} fps")

try:
    import numpy as np
    sh("[ -f /tmp/mu_dek.pid ] && kill -STOP $(cat /tmp/mu_dek.pid); for p in $(pidof fsrvk mpv); do kill -STOP $p; done; pkill -STOP -f '[m]u_demo_gl'")
    time.sleep(0.05)
    fbn = "/sys/class/graphics/fb0/"
    W, H = map(int, open(fbn + "virtual_size").read().split(","))
    BPP = int(open(fbn + "bits_per_pixel").read()) // 8
    ST = int(open(fbn + "stride").read()) if os.path.exists(fbn + "stride") else W * BPP
    if BPP != 4: raise RuntimeError("needs a 32-bit framebuffer")
    fd = os.open("/dev/fb0", os.O_RDWR); fb = mmap.mmap(fd, ST * H)
    scr = np.frombuffer(fb, dtype=np.uint8).reshape(H, ST // 4, 4)[:, :W, :3]   # BGR view, written in place
    frozen = np.array(scr)
    # ---- sounds: SID pulse blips, made up front ----
    quiet = "values=on" in sh("amixer cget name='Headphone Jack' 2>/dev/null")
    R = 22050
    def wav(path, f0, f1, dur):
        N = int(R * dur); t = np.arange(N) / N; f = f0 + (f1 - f0) * t
        ph = np.cumsum(f / R) % 1; v = np.where(ph < 0.35, 1.0, -1.0) * np.minimum(1, np.arange(N) / (R * 0.004)) * (1 - t) ** 0.6
        pcm = (v * 26000).astype("<i2").tobytes()
        open(path, "wb").write(struct.pack("<4sI4s4sIHHIIHH4sI", b"RIFF", 36 + len(pcm), b"WAVE", b"fmt ", 16, 1, 1, R, R * 2, 2, 16, b"data", len(pcm)) + pcm)
    for k, v in {"bleep": (1318.5, 1318.5, 0.12), "blop": (659.3, 622.3, 0.16), "bloop": (329.6, 196.0, 0.34)}.items(): wav(f"/tmp/mu_{k}.wav", *v)
    if not quiet: sh("for c in Master Speaker PCM; do amixer -q sset $c 100% unmute 2>/dev/null; done")
    def blip(k):
        if not quiet: subprocess.Popen(["aplay", "-q", f"/tmp/mu_{k}.wav"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    # ---- 2 fill: Solitaire cascade until the screen is covered in yellow trails ----
    GOLD, CYAN, NAVY, INK = (0, 184, 245), (255, 229, 0), (40, 14, 10), (0, 0, 0)       # BGR
    MU = ["........", ".##..##.", ".##..##.", ".##..##.", ".##..##.", ".######.", ".##.....", "##......"]
    S = max(48, H // 9) // 8 * 8; sc = S // 12; g0 = (S - 8 * sc) // 2
    tile = np.empty((S, S, 3), np.uint8); tile[:] = NAVY
    tile[:3, :] = GOLD; tile[-3:, :] = GOLD; tile[:, :3] = GOLD; tile[:, -3:] = GOLD; tile[3, 3:-3] = INK; tile[3:-3, 3] = INK
    for gy, row in enumerate(MU):
        for gx, ch in enumerate(row):
            if ch == "#": tile[g0 + gy * sc:g0 + (gy + 1) * sc, g0 + gx * sc:g0 + (gx + 1) * sc] = CYAN
    def box(x, y):
        x = int(x); y = int(y); x0, x1 = max(0, x), min(W, x + S); y0, y1 = max(0, y), min(H, y + S)
        if x1 > x0 and y1 > y0: scr[y0:y1, x0:x1] = tile[y0 - y:y1 - y, x0 - x:x1 - x]
    def covered():
        v = scr[::6, ::6]; return float(((v != frozen[::6, ::6]).any(-1)).mean())
    g = H * 4.0; n = 0; T0 = time.time(); cov = 0.0
    TS = 2.2; CAP = 15.0; Q = S // 2                                 # faster fill (Dan 12/03): physics at 2.2x, whole fill capped at 15 s
    while cov < 0.985 and time.time() - T0 < CAP:
        # one box at a time like the Solitaire win; after the first few, each starts where the screen is still uncovered
        if n < 4: x = random.uniform(0, W - S); y = 0.0; vy = 0.0
        else:
            ys, xs = np.nonzero((scr[::Q, ::Q] == frozen[::Q, ::Q]).all(-1))
            if len(ys): i = random.randrange(len(ys)); x = float(min(W - S, xs[i] * Q)); y = float(min(H - S, ys[i] * Q))
            else: x = random.uniform(0, W - S); y = random.uniform(0, H - S)
            vy = random.uniform(-H * 1.2, H * 0.3)
        vx = random.choice((-1, 1)) * random.uniform(W * 0.35, W * 0.7)
        n += 1; t = time.time()
        while -S < x < W and time.time() - T0 < CAP:
            now = time.time(); dt = min(now - t, 1 / 30) * TS; t = now
            for _ in range(6):                                       # substeps: an unbroken yellow trail
                vy += g * dt / 6; x += vx * dt / 6; y += vy * dt / 6
                if y > H - S: y = H - S; vy = -vy * 0.86
                if y < 0: y = 0; vy = abs(vy)
                box(x, y)
            time.sleep(1 / 500)
        cov = covered()
    log(f"fill {n} boxes, {cov * 100:.1f}% covered")
    # ---- 3 melt into psychedelic colour ----
    blip("bleep")
    img = np.array(scr); cols = W // 2 + 1
    off = np.cumsum(np.random.randint(-1, 2, cols)) * 3; off = (off - off.min()) % 48
    off = np.repeat(off, 2)[:W].astype(np.float32)
    yidx = np.arange(H, dtype=np.float32)[:, None]; xidx = np.arange(W)[None, :]
    luma = img.astype(np.float32).mean(-1) / 255.0
    ph = np.array([0.0, 2.094, 4.189], np.float32)
    t0 = time.time(); MELT = 2.2
    while (u := time.time() - t0) < MELT:
        d = np.clip(u * 75 - off / 2.5, 0, None) ** 2 * 0.9               # per-column drop (px), accelerating
        sy = (yidx - d[None, :]).astype(int)
        f = img[np.clip(sy, 0, H - 1), xidx].astype(np.float32)
        l = luma[np.clip(sy, 0, H - 1), xidx]
        k = min(1.0, u / (MELT * 0.6))                                   # bleed toward psychedelic as it melts
        band = (l * 3.0 + yidx / H * 2.0 + xidx / W + u * 1.5)[..., None] * 6.283 + ph
        psy = 127.5 + 127.5 * np.sin(band)
        top = 127.5 + 127.5 * np.sin((yidx / H * 4.0 + xidx / W * 2.0 - u * 2.0)[..., None] * 6.283 + ph)   # what the melt reveals
        f = np.where((sy < 0)[..., None], top, f * (1 - k) + psy * k)
        scr[:] = f.astype(np.uint8)
    log("melt done")
    # ---- 4 GPU wave, fading to black ----
    blip("blop")
    try:
        for fr in gpu_wave(np.array(scr), 3.2, blip): scr[:] = fr
    except Exception as x:
        log("gpu wave skipped:", repr(x)[:120])
    # ---- 5 blackout ----
    scr[:] = 0; blip("bloop")
    time.sleep(0.9 if not TEST else 1.2)
except Exception as x:
    open("/tmp/mu_bye.err", "w").write(repr(x)); print("err", repr(x))
end()
