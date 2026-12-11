#!/usr/bin/env python3
"""glplay.py: the GLES2 game player for GPUs with no Vulkan (Ironlake, Sandy Bridge, TeraScale, pre-Kepler). Step 3 of
ext/gles2/PLAN.md (Dan 12/11 "build the GLES2 path, turn on the gpu"): libretro core -> GLES2 texture -> FSR 1 (EASU + RCAS,
fsr1_gles2.py, on the GPU) -> read back -> the panel (/dev/fb0), 4:3 centred. Host loop after prototypes/carts/play.py.

  python3 glplay.py CORE.so ROM [--mode fsr|easu|sharp|crt|cpu] [--out WxH] [--prx 0|1] [--sound default] [--seconds N]
Modes: fsr = EASU + RCAS (best picture), easu = FSR 1 upscale without the sharpen pass, sharp = one-pass sharp-bilinear on the
GPU (pixel-art clean, fastest), crt = sharp + scanlines and slot mask, cpu = nearest scale with numpy (no GPU, for comparison).
Keys: arrows, Z = B, X = A, A = Y, S = X, Q/W = L/R, ENTER = START, RIGHT SHIFT or BACKSPACE = SELECT, ESC = quit.
Colour: XRGB8888 frames go to the GPU as they are (bytes B,G,R,X). FSR 1's luma weights red and blue the same, so the result
comes back in the panel's own BGRX order: no colour work on the CPU. RGB565 / 0RGB1555 frames are widened with numpy first.
Core options: EMUOPT ("k=v;k=v", mu_play.sh adds presets/<title>.opt), system dir EMUSYS, as fsrvk.
Prints "GLPLAY ..." lines (fps, emulate ms, GPU FSR ms, copy-out ms) every 2 s and at the end.
"""
import ctypes as C, mmap, os, select, struct, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from fsr1_gles2 import FsrGL
KMS = None

A = sys.argv[1:]; core, rom = A[0], A[1]
opt = lambda k, d=None: A[A.index(k) + 1] if k in A else d
PRX = opt("--prx", "0") == "1"; SOUND = opt("--sound"); SECS = float(opt("--seconds", "0")); MODE = opt("--mode", os.environ.get("GLPLAY_MODE", "sharp"))
NOFSR = MODE == "cpu"
# --kms 1 (default when /dev/dri/card0 exists): the last pass is drawn into a scanout buffer and page-flipped (kms.py), no read
# back and no fb0 copy. --kms 0, or any KMS failure, keeps the read back + /dev/fb0 copy.
USEKMS = not NOFSR and opt("--kms", os.environ.get("GLPLAY_KMS", "1")) == "1" and os.path.exists("/dev/dri/card0")

SHARP_FS = b"""precision highp float; uniform sampler2D t; uniform vec2 isz; uniform vec2 osz;
void main(){   // sharp bilinear: integer prescale, then one bilinear tap -> crisp pixels, no shimmer (one fetch per pixel)
  vec2 uv = floor(gl_FragCoord.xy) + 0.5; vec2 tx = uv * isz / osz; float s = max(1.0, floor(osz.y / isz.y));
  vec2 f = fract(tx); vec2 r = clamp((f - 0.5) * s + 0.5, 0.0, 1.0); vec2 p = floor(tx) + r;
  vec3 c = texture2D(t, p / isz).rgb;
#ifdef CRT
  // CRT (mu_play.sh crt, Dan 12/04, GLES2 version): dark gap between source lines, the bright parts bloom into it, slot mask
  float y = fract(tx.y) - 0.5; float l = dot(c, vec3(0.299, 0.587, 0.114));
  float beam = exp(-y * y * mix(22.0, 9.0, l)); float mask = 0.88 + 0.12 * step(1.0, mod(floor(gl_FragCoord.x), 3.0));
  c = c * beam * mask * 1.25;
#endif
  gl_FragColor = vec4(c, 1.0); }"""


class SharpGL(FsrGL):
    """One pass on the GPU; same EGL/texture/FBO setup as FsrGL, its own program (linear filtering on the input)."""
    def __init__(s, node, w, h, W, H, crt=False):
        FsrGL.__init__(s, node, w, h, W, H, False); g = s.gl
        s.ps = s.prog((b"#define CRT 1\n" if crt else b"") + SHARP_FS); g.glUseProgram(s.ps)
        g.glUniform2f(g.glGetUniformLocation(s.ps, b"isz"), w, h); g.glUniform2f(g.glGetUniformLocation(s.ps, b"osz"), W, H); g.glUniform1i(g.glGetUniformLocation(s.ps, b"t"), 0)
        g.glBindTexture(0xDE1, s.t[0]); g.glTexParameteri(0xDE1, 0x2800, 0x2601); g.glTexParameteri(0xDE1, 0x2801, 0x2601)
    def run(s, sync_between=False):
        g = s.gl; g.glBindFramebuffer(0x8D40, s.f[1]); g.glUseProgram(s.ps); g.glBindTexture(0xDE1, s.t[0]); g.glDrawArrays(5, 0, 4); g.glFinish(); return 0, 0

# ---- panel ----
q = "/sys/class/graphics/fb0/"; rd = lambda p: open(q + p).read().strip()
PW, PH = map(int, rd("virtual_size").split(",")); ST = int(rd("stride")); assert rd("bits_per_pixel") == "32", "32 bpp framebuffer only"
if opt("--out"): OW, OH = map(int, opt("--out").lower().split("x"))
else: OH = PH; OW = min(PW, OH * 4 // 3)
OX, OY = (PW - OW) // 2, (PH - OH) // 2
fbf = open("/dev/fb0", "r+b"); fbm = mmap.mmap(fbf.fileno(), ST * PH); fbv = np.frombuffer(fbm, np.uint8).reshape(PH, ST)
fbv[:] = 0

# ---- libretro ----
L = C.CDLL(core); fmt = 0; cur = None; pend = []
class Info(C.Structure): _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]
class Sys(C.Structure): _fields_ = [("name", C.c_char_p), ("ver", C.c_char_p), ("ext", C.c_char_p), ("full", C.c_bool), ("block", C.c_bool)]
class AV(C.Structure): _fields_ = [("g", C.c_uint * 4), ("asp", C.c_float), ("fps", C.c_double), ("rate", C.c_double)]
ENV = C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p); VID = C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t)
AU = C.CFUNCTYPE(None, C.c_int16, C.c_int16); AB = C.CFUNCTYPE(C.c_size_t, C.POINTER(C.c_int16), C.c_size_t); PO = C.CFUNCTYPE(None)
IN = C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint)
SAVE = os.environ.get("MU_SAVE", "/tmp").encode(); pad = [0] * 16; held = set(); quit_req = [False]; kbcb = [None]
# core options as fsrvk takes them (Dan 12/02 presets): EMUOPT="key=value;key=value", the title's own first, presets/<title>.opt after
OPTS = dict(kv.split("=", 1) for kv in os.environ.get("EMUOPT", "").split(";") if "=" in kv); used = set()
OPTB = {k: C.c_char_p(v.strip().encode()) for k, v in OPTS.items()}   # kept alive: the core holds the pointer
OPTS = {k.strip(): v for k, v in OPTS.items()}; OPTB = {k.strip(): b for k, b in OPTB.items()}
SYSDIR = os.environ.get("EMUSYS", "").encode() or SAVE
LOGF = C.CFUNCTYPE(None, C.c_int, C.c_char_p)   # retro_log_printf_t is variadic: only level + format are read (x86-64 SysV)
@LOGF
def logcb(lv, fm):
    if lv >= 3: print("GLPLAY core error:", (fm or b"").decode(errors="replace").strip()[:160], flush=True)
class LogIf(C.Structure): _fields_ = [("log", LOGF)]
class Var(C.Structure): _fields_ = [("key", C.c_char_p), ("value", C.c_char_p)]
ESCHOLD = os.environ.get("ESCHOLD") == "1"   # as fsrvk: ESC goes to the core; held 1.5 s it ends the player (DEK: text launcher)
class KbCb(C.Structure): _fields_ = [("cb", C.CFUNCTYPE(None, C.c_bool, C.c_uint, C.c_uint32, C.c_uint16))]
# evdev code -> RETROK (libretro keyboard ids are SDL 1.2 style: ASCII for printable keys)
RK = {1: 27, 14: 8, 15: 9, 28: 13, 57: 32, 103: 273, 108: 274, 106: 275, 105: 276, 42: 304, 54: 303, 29: 306, 97: 305, 56: 308,
      12: 45, 13: 61, 51: 44, 52: 46, 53: 47, 39: 59, 40: 39, 41: 96, 26: 91, 27: 93, 43: 92, 104: 280, 109: 281, 102: 278, 107: 279, 111: 127}
RK.update({2 + i: ord("1234567890"[i]) for i in range(10)})
for row, start in (("qwertyuiop", 16), ("asdfghjkl", 30), ("zxcvbnm", 44)): RK.update({start + i: ord(c) for i, c in enumerate(row)})
RK.update({59 + i: 282 + i for i in range(10)}); RK.update({87: 292, 88: 293})

@ENV
def env(cmd, d):
    global fmt
    if cmd == 10: fmt = C.cast(d, C.POINTER(C.c_int))[0]; return fmt in (0, 1, 2)
    if cmd == 9: C.cast(d, C.POINTER(C.c_char_p))[0] = SYSDIR; return True      # system dir: EMUSYS (BIOS, DOS conf, wads) as fsrvk
    if cmd == 31: C.cast(d, C.POINTER(C.c_char_p))[0] = SAVE; return True
    if cmd == 15:                                                             # GET_VARIABLE: EMUOPT (title options + presets/<title>.opt)
        v = C.cast(d, C.POINTER(Var))[0]; k = (v.key or b"").decode(errors="replace")
        if k in OPTS: C.cast(d, C.POINTER(Var))[0].value = OPTB[k]; used.add(k); return True
        return False
    if cmd == 17: C.cast(d, C.POINTER(C.c_bool))[0] = False; return True       # GET_VARIABLE_UPDATE: options never change mid-run
    if cmd == 27: C.cast(d, C.POINTER(LogIf))[0].log = logcb; return True       # GET_LOG_INTERFACE: prboom calls it unchecked (segfault)
    if cmd == 3: C.cast(d, C.POINTER(C.c_bool))[0] = True; return True       # can dupe frames
    if cmd == 7: quit_req[0] = True; return True                            # SHUTDOWN (the DEK menu after a pick)
    if cmd == 12: kbcb[0] = C.cast(d, C.POINTER(KbCb))[0].cb; return True     # SET_KEYBOARD_CALLBACK
    return False

@VID
def vid(d, w, h, p):
    global cur
    if d: cur = (w, h, p, C.string_at(d, p * h))

@AU
def au(l, r):
    if SOUND: pend.append(struct.pack("<hh", l, r))

@AB
def ab(p, k):
    if k and SOUND: pend.append(C.string_at(p, 4 * k))
    return k

@PO
def poll(): pass

@IN
def inp(port, dev, idx, i):
    if port: return 0
    if dev == 1: return pad[i] if i < 16 else 0
    if dev == 3: return 1 if i in held else 0     # RETRO_DEVICE_KEYBOARD
    return 0

for f, c in (("environment", env), ("video_refresh", vid), ("audio_sample", au), ("audio_sample_batch", ab), ("input_poll", poll), ("input_state", inp)):
    getattr(L, "retro_set_" + f)(c)
L.retro_init(); si = Sys(); L.retro_get_system_info(C.byref(si)); L.retro_load_game.restype = C.c_bool
data = open(rom, "rb").read(); buf = C.create_string_buffer(data, len(data))
assert L.retro_load_game(C.byref(Info(rom.encode(), C.cast(buf, C.c_void_p) if not si.full else None, len(data) if not si.full else 0, None))), "core refused the game"
av = AV(); L.retro_get_system_av_info(C.byref(av)); HZ = av.fps or 60.0; RATE = round(av.rate) or 44100

def frame_bgrx():
    """Current core frame as contiguous BGRX bytes, (w, h)."""
    w, h, p, b = cur
    if fmt == 1:
        a = np.frombuffer(b, np.uint8).reshape(h, p)[:, :w * 4]
        return np.ascontiguousarray(a), w, h
    v = np.frombuffer(b, "<u2").reshape(h, p // 2)[:, :w].astype(np.uint32)
    if fmt == 2: r, g, u = v >> 11, v >> 5 & 63, v & 31; x = (r << 3 | r >> 2) << 16 | (g << 2 | g >> 4) << 8 | (u << 3 | u >> 2)
    else: r, g, u = v >> 10 & 31, v >> 5 & 31, v & 31; x = (r << 3 | r >> 2) << 16 | (g << 3 | g >> 2) << 8 | (u << 3 | u >> 2)
    return np.ascontiguousarray(x).view(np.uint8).reshape(h, w * 4), w, h

# ---- keys ----
KEYS = {103: 4, 108: 5, 105: 6, 106: 7, 44: 0, 45: 8, 30: 1, 31: 9, 16: 10, 17: 11, 28: 3, 54: 2, 14: 2}
EV = struct.Struct("llHHi"); kfd = []
for ln in open("/proc/bus/input/devices").read().split("\n"):
    if ln.startswith("H: Handlers=") and "kbd" in ln:
        for x in ln.split("=", 1)[1].split():
            if x.startswith("event"):
                try: kfd.append(os.open("/dev/input/" + x, os.O_RDONLY | os.O_NONBLOCK))
                except OSError: pass

def keys():
    for fd in select.select(kfd, [], [], 0)[0] if kfd else []:
        try: d = os.read(fd, EV.size * 64)
        except OSError: continue
        for i in range(0, len(d) - EV.size + 1, EV.size):
            _, _, ty, code, val = EV.unpack_from(d, i)
            if ty != 1 or val == 2: continue
            if code == 1 and not ESCHOLD and val == 1: return False
            if code == 1 and ESCHOLD: esc[0] = time.time() if val else 0
            if code in KEYS: pad[KEYS[code]] = 1 if val else 0
            k = RK.get(code)
            if k:
                (held.add if val else held.discard)(k)
                if kbcb[0]: kbcb[0](bool(val), k, k if 32 <= k < 127 else (13 if k == 13 else 0), 0)
    if esc[0] and time.time() - esc[0] > 1.5: return False
    return not quit_req[0]
esc = [0]

# ---- sound (the card's clock paces the frames when on) ----
class Snd:
    def __init__(s, dev):
        a = s.a = C.CDLL("libasound.so.2"); s.h = C.c_void_p(); s.under = 0
        a.snd_pcm_writei.restype = C.c_long; a.snd_pcm_writei.argtypes = [C.c_void_p, C.c_char_p, C.c_ulong]; a.snd_pcm_recover.argtypes = [C.c_void_p, C.c_int, C.c_int]
        assert a.snd_pcm_open(C.byref(s.h), dev.encode(), 0, 0) >= 0, "sound open"
        assert a.snd_pcm_set_params(s.h, 2, 3, 2, RATE, 1, 100000) >= 0, "sound params"
    def put(s, b):
        n = len(b) // 4; k = 0
        while k < n:
            e = s.a.snd_pcm_writei(s.h, b[4 * k:], n - k)
            if e < 0:
                s.under += e == -32; s.a.snd_pcm_recover(s.h, int(e), 1); continue
            k += e
try: snd = Snd(SOUND) if SOUND else None
except (AssertionError, OSError) as e: print(f"GLPLAY no sound ({e}): time pacing", flush=True); snd = None; SOUND = None

# ---- loop ----
G = None; gw = gh = 0; t0 = tl = time.time(); n = nl = 0; late = 0; Te = Tg = Tc = 0.0; Se = Sg = Sc = 0.0
print(f"GLPLAY start {si.name.decode()} {si.ver.decode()} {HZ:.2f} Hz -> {OW}x{OH} at {OX},{OY} on {PW}x{PH}, mode {MODE}" + (f" PRX={int(PRX)}" if MODE in ("fsr", "easu") else ""), flush=True)
try:
    while keys():
        a0 = time.perf_counter(); L.retro_run(); a1 = time.perf_counter()
        if cur is None: continue
        img, w, h = frame_bgrx()
        if NOFSR:   # nearest scale on the CPU, for comparison
            sy = np.arange(OH) * h // OH; sx = np.arange(OW) * w // OW
            out = img.reshape(h, w, 4)[sy][:, sx].reshape(OH, OW * 4); a2 = a3 = time.perf_counter()
        else:
            if (w, h) != (gw, gh):
                if KMS: KMS.close(); KMS = None
                node = "/dev/dri/card0" if USEKMS else "/dev/dri/renderD128"
                mk = lambda nd: SharpGL(nd, w, h, OW, OH, MODE == "crt") if MODE in ("sharp", "crt") else FsrGL(nd, w, h, OW, OH, PRX)
                G = mk(node); gw, gh = w, h
                if USEKMS:
                    try:
                        from kms import Kms; KMS = Kms(G)
                    except Exception as ex:
                        import traceback; traceback.print_exc()
                        print(f"GLPLAY kms off ({ex}): fb0 copy", flush=True); USEKMS = False; G = mk("/dev/dri/renderD128")
                print(f"GLPLAY gpu {G.name}, input {w}x{h}, out {'KMS scanout' if KMS else 'fb0 copy'}", flush=True)
            G.upload(img.tobytes())
            if MODE == "easu": G.run_easu()
            else: G.run(False)
            a2 = time.perf_counter()
            if KMS:
                KMS.show(G.t[1] if MODE == "easu" else G.t[2]); out = None
                if n == 120 and os.environ.get("GLPLAY_SHOT"): KMS.shot(os.environ["GLPLAY_SHOT"])   # test: what the panel shows
            else: out = np.frombuffer(G.read(0 if MODE == "easu" else 1), np.uint8).reshape(OH, OW * 4)
            a3 = time.perf_counter()
        if out is not None: fbv[OY:OY + OH, OX * 4:(OX + OW) * 4] = out
        a4 = time.perf_counter()
        Te += a1 - a0; Tg += a2 - a1; Tc += a4 - a2; Se += a1 - a0; Sg += a2 - a1; Sc += a4 - a2; n += 1
        if snd and pend:
            b = b"".join(pend); pend.clear(); snd.put(b)
        elif not snd:
            pend.clear(); d = t0 + n / HZ - time.time()
            if d > 0: time.sleep(d)
            elif d < -1 / HZ: late += 1; t0 = time.time() - n / HZ
        now = time.time()
        if now - tl >= 2:
            k = n - nl; print(f"GLPLAY {k / (now - tl):.1f} fps of {HZ:.1f} | emulate {1000 * Se / k:.1f} ms | GPU {1000 * Sg / k:.1f} ms | "
                              f"copy out {1000 * Sc / k:.1f} ms | {MODE} | late {late}" + (f" | underruns {snd.under}" if snd else ""), flush=True)
            tl, nl = now, n; Se = Sg = Sc = 0.0
        if SECS and now - t0 >= SECS and not snd: break
        if SECS and snd and n >= SECS * HZ: break
finally:
    if KMS: KMS.close()
    fbv[:] = 0; del fbv; fbm.close(); fbf.close()
wall = max(1e-6, time.time() - t0 if not snd else n / HZ)
print(f"GLPLAY done {n} frames: emulate {1000 * Te / max(1, n):.2f} ms, GPU {1000 * Tg / max(1, n):.2f} ms, copy out {1000 * Tc / max(1, n):.2f} ms a frame; "
      f"options {len(used)} of {len(OPTS)} used{(' (' + ','.join(sorted(set(OPTS) - used)) + ' not asked by the core)') if set(OPTS) - used else ''}; "
      f"{'GPU ' + G.name if G else 'CPU nearest'} mode {MODE} {OW}x{OH} {'KMS scanout, ' + str(KMS.flips) + ' flips, flip wait ' + format(1000 * KMS.waits / max(1, n), '.2f') + ' ms' if KMS else 'fb0 copy'}; late {late}", flush=True)
