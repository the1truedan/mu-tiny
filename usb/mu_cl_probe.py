#!/usr/bin/env python3
# mu_cl_probe.py: real GPU compute proof for mu_pwned.sh. For every OpenCL GPU (Mesa rusticl: Intel iris Gen8+,
# AMD radeonsi GCN+, NVIDIA nouveau), run a 512x512 matmul on the card, check it against numpy, time it.
# One JSON line per GPU. llvmpipe (CPU) is left out on purpose: it is not GPU access.
# No tinygrad, no pyopencl: plain ctypes on the OpenCL loader; needs py3-numpy opencl mesa-rusticl.
import ctypes as C, json, os, sys, time
try:
    import numpy as np
except ImportError:  # numpy arrives with the second pull (mu_pull2.sh, Dan 12/07 "go tinier")
    print(json.dumps({"error": "no numpy yet (second pull pending: mu_pull2.sh)"})); sys.exit(0)

os.environ.setdefault("RUSTICL_ENABLE", "iris,radeonsi,nouveau,r600")
cl = None
for lib in ("libOpenCL.so.1", "libOpenCL.so"):  # ICD loader (apk opencl); rusticl.so exports only ICD entry points
    try:
        cl = C.CDLL(lib); break
    except OSError:
        pass
if cl is None:
    print(json.dumps({"error": "no OpenCL library (apk add opencl mesa-rusticl)"})); sys.exit(0)

VEND = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "INTEL"}
P = C.c_void_p
for f in ("clCreateContext", "clCreateCommandQueue", "clCreateProgramWithSource", "clCreateKernel", "clCreateBuffer"):
    getattr(cl, f).restype = P
cl.clCreateBuffer.argtypes = [P, C.c_uint64, C.c_size_t, P, C.POINTER(C.c_int)]
cl.clSetKernelArg.argtypes = [P, C.c_uint, C.c_size_t, P]
cl.clEnqueueNDRangeKernel.argtypes = [P, P, C.c_uint, P, C.POINTER(C.c_size_t), P, C.c_uint, P, P]
cl.clEnqueueReadBuffer.argtypes = [P, P, C.c_uint, C.c_size_t, C.c_size_t, P, C.c_uint, P, P]
cl.clGetDeviceInfo.argtypes = [P, C.c_uint, C.c_size_t, P, P]

# 16x16 local-memory tiles, column index on dim 0 so neighbouring work-items read neighbouring floats (coalesced).
# 11/30 Asus GT 745M at 0f: the old naive kernel (row index on dim 0) did 1.0 GFLOPS, this one 28.6, same clock.
SRC = b"""#define T 16
__kernel void mm(__global const float*a, __global const float*b, __global float*c, int n){
  __local float As[T][T], Bs[T][T];
  int tx = get_local_id(0), ty = get_local_id(1), j = get_global_id(0), i = get_global_id(1); float s = 0.0f;
  for (int t = 0; t < n; t += T) {
    As[ty][tx] = a[i*n + t + tx]; Bs[ty][tx] = b[(t+ty)*n + j];
    barrier(CLK_LOCAL_MEM_FENCE);
    for (int k = 0; k < T; k++) s += As[ty][k] * Bs[k][tx];
    barrier(CLK_LOCAL_MEM_FENCE); }
  c[i*n+j] = s; }"""
# reg4 (Dan 12/11): 64x64 tiles, 4x4 outputs per work-item kept in registers, so each local-memory read feeds 4 FMAs
# instead of 1. bench/opencl: NUC UHD 620 26.2 -> 59.7 GFLOPS (rusticl), Asus GT 745M 28.7 -> 30.6; raw FMA peaks 353 / 394.
# run() tries mm4 first and falls back to the 16x16 kernel above if it fails to build or gives a wrong answer.
SRC4 = b"""#define TS 64
#define TSK 16
#define WPT 4
#define RTS 16
__kernel __attribute__((reqd_work_group_size(16,16,1)))
void mm4(__global const float*A, __global const float*B, __global float*Cm, int n){
  int tx = get_local_id(0), ty = get_local_id(1);
  int gx = get_group_id(0)*TS, gy = get_group_id(1)*TS, lid = ty*16 + tx;
  __local float As[TS][TSK+1]; __local float Bs[TSK][TS+1];
  float acc[WPT][WPT];
  for (int y = 0; y < WPT; y++) for (int x = 0; x < WPT; x++) acc[y][x] = 0.0f;
  for (int t = 0; t < n; t += TSK) {
    for (int l = 0; l < 4; l++) { int idx = lid + l*256; int r = idx / TSK, c = idx % TSK; As[r][c] = A[(gy+r)*n + t + c]; }
    for (int l = 0; l < 4; l++) { int idx = lid + l*256; int r = idx / TS, c = idx % TS; Bs[r][c] = B[(t+r)*n + gx + c]; }
    barrier(CLK_LOCAL_MEM_FENCE);
    for (int k = 0; k < TSK; k++) {
      float bv[WPT];
      for (int x = 0; x < WPT; x++) bv[x] = Bs[k][tx + x*RTS];
      for (int y = 0; y < WPT; y++) { float av = As[ty + y*RTS][k]; for (int x = 0; x < WPT; x++) acc[y][x] = mad(av, bv[x], acc[y][x]); }
    }
    barrier(CLK_LOCAL_MEM_FENCE); }
  for (int y = 0; y < WPT; y++) for (int x = 0; x < WPT; x++) Cm[(gy+ty+y*RTS)*n + gx+tx+x*RTS] = acc[y][x]; }
"""

def info(dev, key, kind="str"):
    buf = C.create_string_buffer(256)
    cl.clGetDeviceInfo(dev, key, 256, buf, None)
    return buf.value.decode(errors="replace").strip() if kind == "str" else C.cast(buf, C.POINTER(C.c_uint)).contents.value

def run(dev, n=1024):
    r = run1(dev, n, SRC4, b"mm4", (n // 4, n // 4))
    if r.get("ok"):
        r["kernel"] = "reg4x4_64"; return r
    r16 = run1(dev, n, SRC, b"mm", (n, n)); r16["kernel"] = "tiled16"; r16["reg4"] = r.get("why", "wrong result"); return r16

def run1(dev, n, SRCK, name, gsz):
    err = C.c_int(0); d = P(dev)
    ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(err))
    q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(err))
    src = C.c_char_p(SRCK)
    prog = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(src), None, C.byref(err))
    if cl.clBuildProgram(P(prog), 1, C.byref(d), None, None, None) != 0:
        return {"ok": False, "why": "kernel build failed"}
    k = cl.clCreateKernel(P(prog), name, C.byref(err))
    a = np.random.rand(n, n).astype(np.float32); b = np.random.rand(n, n).astype(np.float32)
    out = np.empty_like(a); nb = a.nbytes
    RO_COPY, WO = (1 << 2) | (1 << 5), 1 << 1
    bufs = [cl.clCreateBuffer(P(ctx), RO_COPY, nb, a.ctypes.data_as(P), C.byref(err)),
            cl.clCreateBuffer(P(ctx), RO_COPY, nb, b.ctypes.data_as(P), C.byref(err)),
            cl.clCreateBuffer(P(ctx), WO, nb, None, C.byref(err))]
    for i, m in enumerate(bufs):
        mp = P(m); cl.clSetKernelArg(P(k), i, C.sizeof(P), C.byref(mp))
    ni = C.c_int(n); cl.clSetKernelArg(P(k), 3, C.sizeof(ni), C.byref(ni))
    gs = (C.c_size_t * 2)(*gsz); ls = (C.c_size_t * 2)(16, 16)
    def go():
        if cl.clEnqueueNDRangeKernel(P(q), P(k), 2, None, gs, ls, 0, None, None) != 0:
            raise RuntimeError("enqueue failed")
        cl.clFinish(P(q))
    go()
    cl.clEnqueueReadBuffer(P(q), P(bufs[2]), 1, 0, nb, out.ctypes.data_as(P), 0, None, None)
    ok = bool(np.allclose(out, a @ b, rtol=1e-3, atol=1e-2))
    t = time.time(); reps = 5
    for _ in range(reps): go()
    dt = (time.time() - t) / reps
    return {"ok": ok, "gflops": round(2 * n ** 3 / dt / 1e9, 1)}

# GPU or CUSTOM: rusticl lists older GPUs it cannot make fully conformant as CL_DEVICE_TYPE_CUSTOM, not GPU (AMD Kabini GCN 1.1
# on the Inspiron 5555, 12/10: "radeonsi, kabini, ACO", type 16, and the probe said "no OpenCL GPU"). CPU devices stay out.
GPU = C.c_uint64(0xFFFFFFFF if os.environ.get("MU_CL_ALL") else (1 << 2) | (1 << 4))  # MU_CL_ALL=1: test on llvmpipe too
nplat = C.c_uint(0); cl.clGetPlatformIDs(0, None, C.byref(nplat))
plats = (P * max(nplat.value, 1))(); cl.clGetPlatformIDs(nplat.value, plats, None)
seen = 0
for pl in plats[:nplat.value]:
    nd = C.c_uint(0)
    if cl.clGetDeviceIDs(P(pl), GPU, 0, None, C.byref(nd)) != 0 or nd.value == 0:
        continue
    devs = (P * nd.value)(); cl.clGetDeviceIDs(P(pl), GPU, nd.value, devs, None)
    for dv in devs:
        seen += 1
        if not os.environ.get("MU_CL_ALL") and "llvmpipe" in info(dv, 0x102B): continue
        r = {"vendor": VEND.get(info(dv, 0x1001, "u32"), "OTHER"), "name": info(dv, 0x102B), "driver": info(dv, 0x102D)}
        try:
            r.update(run(dv))
        except Exception as e:
            r.update({"ok": False, "why": str(e)[:120]})
        print(json.dumps(r), flush=True)
if seen == 0:
    print(json.dumps({"error": "no OpenCL GPU (driver not bound, or a GPU rusticl does not cover)"}))
