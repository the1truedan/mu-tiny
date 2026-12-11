"""kms.py: KMS scanout for the GLES2 player (ext/gles2/PLAN.md, after step 3; Dan 12/11 "go").
The last GPU pass draws straight into a buffer the display controller reads (a GBM buffer object, scanout + rendering), and
a DRM page flip shows it at the next vblank. That replaces glReadPixels + the /dev/fb0 copy (11-12 ms a frame at 1066x800
on the E6410 Ironlake).

  K = Kms(G)          # G = an FsrGL/SharpGL made on /dev/dri/card0 (its GBM device + EGL display are reused)
  K.show(tex)         # blit texture `tex` (W x H, the final pass) into the back buffer at the 4:3 offset, flip
  K.close()           # waits for the last flip, puts the console's own framebuffer back on the CRTC

Colour: the player's bytes are B,G,R,X in GL's "RGBA" channels. The buffers are XBGR8888 to GL (channel r -> byte 0) and the
same memory goes to KMS as XRGB8888 (byte 0 = blue), so the panel gets the bytes unchanged, as with the fb0 copy.
Rows: GL row 0 is byte row 0 of the buffer, as in the read back, so no flip is needed.
Needs DRM master on card0 (root, no X or other KMS client). Any failure raises: the player falls back to fb0.
"""
import ctypes as C, os, select

P = C.c_void_p


class ModeInfo(C.Structure):
    _fields_ = [("clock", C.c_uint32)] + [(n, C.c_uint16) for n in ("hdisplay", "hsync_start", "hsync_end", "htotal", "hskew",
                "vdisplay", "vsync_start", "vsync_end", "vtotal", "vscan")] + [("vrefresh", C.c_uint32), ("flags", C.c_uint32),
                ("type", C.c_uint32), ("name", C.c_char * 32)]


class Res(C.Structure):
    _fields_ = [("count_fbs", C.c_int), ("fbs", C.POINTER(C.c_uint32)), ("count_crtcs", C.c_int), ("crtcs", C.POINTER(C.c_uint32)),
                ("count_connectors", C.c_int), ("connectors", C.POINTER(C.c_uint32)), ("count_encoders", C.c_int),
                ("encoders", C.POINTER(C.c_uint32)), ("min_width", C.c_uint32), ("max_width", C.c_uint32),
                ("min_height", C.c_uint32), ("max_height", C.c_uint32)]


class Conn(C.Structure):
    _fields_ = [("connector_id", C.c_uint32), ("encoder_id", C.c_uint32), ("connector_type", C.c_uint32),
                ("connector_type_id", C.c_uint32), ("connection", C.c_int), ("mmWidth", C.c_uint32), ("mmHeight", C.c_uint32),
                ("subpixel", C.c_int), ("count_modes", C.c_int), ("modes", C.POINTER(ModeInfo)), ("count_props", C.c_int),
                ("props", P), ("prop_values", P), ("count_encoders", C.c_int), ("encoders", C.POINTER(C.c_uint32))]


class Enc(C.Structure):
    _fields_ = [("encoder_id", C.c_uint32), ("encoder_type", C.c_uint32), ("crtc_id", C.c_uint32),
                ("possible_crtcs", C.c_uint32), ("possible_clones", C.c_uint32)]


class Crtc(C.Structure):
    _fields_ = [("crtc_id", C.c_uint32), ("buffer_id", C.c_uint32), ("x", C.c_uint32), ("y", C.c_uint32), ("width", C.c_uint32),
                ("height", C.c_uint32), ("mode_valid", C.c_int), ("mode", ModeInfo), ("gamma_size", C.c_int)]


BLIT_FS = b"""precision highp float; uniform sampler2D t; uniform vec2 off; uniform vec2 osz;
void main(){ gl_FragColor = vec4(texture2D(t, (gl_FragCoord.xy - off) / osz).rgb, 1.0); }"""

XB24, XR24 = 0x34324258, 0x34325258
SCANOUT, RENDERING = 1, 4


class Kms:
    def __init__(s, G):
        s.G = G; g = G.gl; fd = G.fd; s.fd = fd; s.flips = 0; s.waits = 0.0
        d = s.drm = C.CDLL("libdrm.so.2")
        d.drmModeGetResources.restype = C.POINTER(Res); d.drmModeGetConnector.restype = C.POINTER(Conn)
        d.drmModeGetEncoder.restype = C.POINTER(Enc); d.drmModeGetCrtc.restype = C.POINTER(Crtc)
        d.drmModeSetCrtc.argtypes = [C.c_int, C.c_uint32, C.c_uint32, C.c_uint32, C.c_uint32, C.POINTER(C.c_uint32), C.c_int, C.POINTER(ModeInfo)]
        d.drmModeAddFB.argtypes = [C.c_int, C.c_uint32, C.c_uint32, C.c_uint8, C.c_uint8, C.c_uint32, C.c_uint32, C.POINTER(C.c_uint32)]
        d.drmModePageFlip.argtypes = [C.c_int, C.c_uint32, C.c_uint32, C.c_uint32, P]
        d.drmSetMaster(fd)   # opening card0 first as root already makes us master; a failure shows at SetCrtc
        r = d.drmModeGetResources(fd); assert r, "drmModeGetResources (not a KMS node?)"; r = r[0]
        s.conn = s.crtc = None
        for i in range(r.count_connectors):
            c = d.drmModeGetConnector(fd, r.connectors[i])
            if c and c[0].connection == 1 and c[0].count_modes > 0 and c[0].encoder_id:
                e = d.drmModeGetEncoder(fd, c[0].encoder_id)
                if e and e[0].crtc_id: s.conn, s.crtc = c[0].connector_id, e[0].crtc_id; break
        assert s.crtc, "no lit connector with a CRTC"
        s.saved = d.drmModeGetCrtc(fd, s.crtc)[0]; assert s.saved.mode_valid, "CRTC has no mode"
        s.mode = ModeInfo(); C.pointer(s.mode)[0] = s.saved.mode
        s.PW, s.PH = s.mode.hdisplay, s.mode.vdisplay
        gbm, e = G.gbm, G.e
        gbm.gbm_bo_create.restype = P; gbm.gbm_bo_create.argtypes = [P, C.c_uint32, C.c_uint32, C.c_uint32, C.c_uint32]
        gbm.gbm_bo_get_handle.restype = C.c_uint64; gbm.gbm_bo_get_handle.argtypes = [P]
        gbm.gbm_bo_get_stride.restype = C.c_uint32; gbm.gbm_bo_get_stride.argtypes = [P]; gbm.gbm_bo_destroy.argtypes = [P]
        cre = C.CFUNCTYPE(P, P, P, C.c_uint, P, P)(e.eglGetProcAddress(b"eglCreateImageKHR"))
        tgt = C.CFUNCTYPE(None, C.c_uint, P)(e.eglGetProcAddress(b"glEGLImageTargetTexture2DOES"))
        s.bo, s.fb, s.tex, s.fbo = [], [], [], []
        for k in range(2):
            bo = gbm.gbm_bo_create(G.dev, s.PW, s.PH, XB24, SCANOUT | RENDERING); assert bo, "gbm_bo_create XBGR8888 scanout"
            img = cre(G.d, None, 0x30B0, bo, None); assert img, "eglCreateImageKHR(EGL_NATIVE_PIXMAP_KHR, gbm_bo)"
            t = C.c_uint(); g.glGenTextures(1, C.byref(t)); g.glBindTexture(0xDE1, t); tgt(0xDE1, img)
            f = C.c_uint(); g.glGenFramebuffers(1, C.byref(f)); g.glBindFramebuffer(0x8D40, f)
            g.glFramebufferTexture2D(0x8D40, 0x8CE0, 0xDE1, t, 0); assert g.glCheckFramebufferStatus(0x8D40) == 0x8CD5, "scanout FBO"
            g.glViewport(0, 0, s.PW, s.PH); g.glClearColor.argtypes = [C.c_float] * 4; g.glClearColor(0.0, 0.0, 0.0, 1.0); g.glClear(0x4000)
            fid = C.c_uint32()
            assert d.drmModeAddFB(fd, s.PW, s.PH, 24, 32, gbm.gbm_bo_get_stride(bo), gbm.gbm_bo_get_handle(bo) & 0xFFFFFFFF, C.byref(fid)) == 0, "drmModeAddFB"
            s.bo.append(bo); s.fb.append(fid.value); s.tex.append(t.value); s.fbo.append(f.value)
        g.glFinish()
        cid = (C.c_uint32 * 1)(s.conn)
        assert d.drmModeSetCrtc(fd, s.crtc, s.fb[0], 0, 0, cid, 1, C.byref(s.mode)) == 0, "drmModeSetCrtc (not DRM master?)"
        s.front, s.pending = 0, False
        W, H = G.W, G.H; s.ox, s.oy = (s.PW - W) // 2, (s.PH - H) // 2
        s.pb = G.prog(BLIT_FS); g.glUseProgram(s.pb)
        g.glUniform2f(g.glGetUniformLocation(s.pb, b"off"), s.ox, s.oy); g.glUniform2f(g.glGetUniformLocation(s.pb, b"osz"), W, H)
        g.glUniform1i(g.glGetUniformLocation(s.pb, b"t"), 0)
        s.ev = (C.c_char * 64)()

    def wait_flip(s):
        """Drain the page-flip event of the last flip (blocks until that vblank if it has not come yet)."""
        if not s.pending: return
        import time; t = time.perf_counter()
        select.select([s.fd], [], [], 0.1); os.read(s.fd, 64); s.pending = False; s.waits += time.perf_counter() - t

    def show(s, tex):
        G = s.G; g = G.gl; b = 1 - s.front
        s.wait_flip()   # the back buffer is free only once the flip away from it is done
        g.glBindFramebuffer(0x8D40, s.fbo[b]); g.glViewport(s.ox, s.oy, G.W, G.H); g.glUseProgram(s.pb)
        g.glBindTexture(0xDE1, tex); g.glDrawArrays(5, 0, 4); g.glFinish(); g.glViewport(0, 0, G.W, G.H)
        if s.drm.drmModePageFlip(s.fd, s.crtc, s.fb[b], 1, None) == 0: s.pending = True; s.front = b; s.flips += 1   # 1 = PAGE_FLIP_EVENT
        else: s.drm.drmModeSetCrtc(s.fd, s.crtc, s.fb[b], 0, 0, (C.c_uint32 * 1)(s.conn), 1, C.byref(s.mode)); s.front = b

    def shot(s, path):
        """Test aid: the front scanout buffer's bytes (PW x PH, B,G,R,X) to a file."""
        G = s.G; g = G.gl; buf = C.create_string_buffer(s.PW * s.PH * 4); g.glBindFramebuffer(0x8D40, s.fbo[s.front])
        g.glReadPixels(0, 0, s.PW, s.PH, 0x1908, 0x1401, buf); open(path, "wb").write(buf.raw)

    def close(s):
        try: s.wait_flip()
        except OSError: pass
        sv = s.saved
        if sv.buffer_id:
            s.drm.drmModeSetCrtc(s.fd, s.crtc, sv.buffer_id, sv.x, sv.y, (C.c_uint32 * 1)(s.conn), 1, C.byref(s.mode))
        for f in s.fb: s.drm.drmModeRmFB(s.fd, f)
        s.drm.drmDropMaster(s.fd)
