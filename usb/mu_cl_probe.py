#!/usr/bin/env python3
# mu_cl_probe.py: real GPU compute proof for mu_pwned.sh. For every OpenCL GPU (Mesa rusticl: Intel iris Gen8+,
# AMD radeonsi GCN+, NVIDIA nouveau), run a 512x512 matmul on the card, check it against numpy, time it.
# One JSON line per GPU. llvmpipe (CPU) is left out on purpose: it is not GPU access.
# No tinygrad, no pyopencl: plain ctypes on the OpenCL loader; needs py3-numpy opencl mesa-rusticl.
import ctypes as C, json, os, sys, time
import numpy as np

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

SRC = b"""__kernel void mm(__global const float*a, __global const float*b, __global float*c, int n){
  int i = get_global_id(0), j = get_global_id(1); float s = 0.0f;
  for (int k = 0; k < n; k++) s += a[i*n+k] * b[k*n+j];
  c[i*n+j] = s; }"""

def info(dev, key, kind="str"):
    buf = C.create_string_buffer(256)
    cl.clGetDeviceInfo(dev, key, 256, buf, None)
    return buf.value.decode(errors="replace").strip() if kind == "str" else C.cast(buf, C.POINTER(C.c_uint)).contents.value

def run(dev, n=512):
    err = C.c_int(0); d = P(dev)
    ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(err))
    q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(err))
    src = C.c_char_p(SRC)
    prog = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(src), None, C.byref(err))
    if cl.clBuildProgram(P(prog), 1, C.byref(d), None, None, None) != 0:
        return {"ok": False, "why": "kernel build failed"}
    k = cl.clCreateKernel(P(prog), b"mm", C.byref(err))
    a = np.random.rand(n, n).astype(np.float32); b = np.random.rand(n, n).astype(np.float32)
    out = np.empty_like(a); nb = a.nbytes
    RO_COPY, WO = (1 << 2) | (1 << 5), 1 << 1
    bufs = [cl.clCreateBuffer(P(ctx), RO_COPY, nb, a.ctypes.data_as(P), C.byref(err)),
            cl.clCreateBuffer(P(ctx), RO_COPY, nb, b.ctypes.data_as(P), C.byref(err)),
            cl.clCreateBuffer(P(ctx), WO, nb, None, C.byref(err))]
    for i, m in enumerate(bufs):
        mp = P(m); cl.clSetKernelArg(P(k), i, C.sizeof(P), C.byref(mp))
    ni = C.c_int(n); cl.clSetKernelArg(P(k), 3, C.sizeof(ni), C.byref(ni))
    gs = (C.c_size_t * 2)(n, n)
    def go():
        if cl.clEnqueueNDRangeKernel(P(q), P(k), 2, None, gs, None, 0, None, None) != 0:
            raise RuntimeError("enqueue failed")
        cl.clFinish(P(q))
    go()
    cl.clEnqueueReadBuffer(P(q), P(bufs[2]), 1, 0, nb, out.ctypes.data_as(P), 0, None, None)
    ok = bool(np.allclose(out, a @ b, rtol=1e-3, atol=1e-2))
    t = time.time(); reps = 5
    for _ in range(reps): go()
    dt = (time.time() - t) / reps
    return {"ok": ok, "gflops": round(2 * n ** 3 / dt / 1e9, 1)}

GPU = C.c_uint64(0xFFFFFFFF if os.environ.get("MU_CL_ALL") else 1 << 2)  # MU_CL_ALL=1: test on llvmpipe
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
        r = {"vendor": VEND.get(info(dv, 0x1001, "u32"), "OTHER"), "name": info(dv, 0x102B), "driver": info(dv, 0x102D)}
        try:
            r.update(run(dv))
        except Exception as e:
            r.update({"ok": False, "why": str(e)[:120]})
        print(json.dumps(r), flush=True)
if seen == 0:
    print(json.dumps({"error": "no OpenCL GPU (driver not bound, or a GPU rusticl does not cover)"}))
