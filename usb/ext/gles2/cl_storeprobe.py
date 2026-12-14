#!/usr/bin/env python3
"""cl_storeprobe.py: what does an r600 rusticl kernel actually write? Output starts as sentinel -7; kernels: const (c[i]=5),
gid (c[i]=i), load (c[i]=a[i]), int (int store), u8. Prints the first values and counts per kernel (Dan 12/14 HD 7570)."""
import ctypes as C, os, sys
import numpy as np
os.environ.setdefault("RUSTICL_ENABLE", "r600")
cl = C.CDLL("libOpenCL.so.1"); P = C.c_void_p; SZ = C.c_size_t
for f in ("clCreateContext", "clCreateCommandQueue", "clCreateProgramWithSource", "clCreateKernel", "clCreateBuffer"): getattr(cl, f).restype = P
cl.clCreateBuffer.argtypes = [P, C.c_uint64, SZ, P, C.POINTER(C.c_int)]; cl.clSetKernelArg.argtypes = [P, C.c_uint, SZ, P]
cl.clEnqueueNDRangeKernel.argtypes = [P, P, C.c_uint, P, C.POINTER(SZ), P, C.c_uint, P, P]
cl.clEnqueueReadBuffer.argtypes = [P, P, C.c_uint, SZ, SZ, P, C.c_uint, P, P]
cl.clGetKernelWorkGroupInfo.argtypes = [P, P, C.c_uint, SZ, P, P]
SRC = b"""__kernel void kconst(__global const float*a, __global float*c){ c[get_global_id(0)]=5.0f; }
__kernel void kgid(__global const float*a, __global float*c){ size_t i=get_global_id(0); c[i]=(float)i; }
__kernel void kload(__global const float*a, __global float*c){ size_t i=get_global_id(0); c[i]=a[i]; }
__kernel void kint(__global const float*a, __global int*c){ size_t i=get_global_id(0); c[i]=(int)i+100; }
__kernel void klid(__global const float*a, __global float*c){ size_t i=get_global_id(0); c[i]=(float)(get_local_id(0)*1000+get_group_id(0)); }"""
n = C.c_uint(0); cl.clGetPlatformIDs(0, None, C.byref(n)); pl = (P * n.value)(); cl.clGetPlatformIDs(n.value, pl, None); d = None
for p in pl:
    nd = C.c_uint(0)
    if cl.clGetDeviceIDs(P(p), C.c_uint64(4), 0, None, C.byref(nd)) or not nd.value: continue
    ds = (P * nd.value)(); cl.clGetDeviceIDs(P(p), C.c_uint64(4), nd.value, ds, None)
    for x in ds:
        b = C.create_string_buffer(128); cl.clGetDeviceInfo(P(x), 0x102B, 128, b, None)
        if b"TURKS" in b.value: d = P(x)
e = C.c_int(0); ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(e)); q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(e))
s = C.c_char_p(SRC); pr = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(s), None, C.byref(e))
bl = cl.clBuildProgram(P(pr), 1, C.byref(d), None, None, None); print("build", bl)
N = 256; a = (np.arange(N, dtype=np.float32) + 0.5)
SEL = sys.argv[1:]
for kn, ls in [x for x in (("kconst", 64), ("kgid", 64), ("kload", 64), ("kint", 64), ("klid", 64), ("kgid", 0)) if not SEL or x[0] in SEL]:
    init = np.full(N, -7, np.int32 if kn == "kint" else np.float32)
    ma = cl.clCreateBuffer(P(ctx), (1 << 2) | (1 << 5), a.nbytes, a.ctypes.data_as(P), C.byref(e))
    mc = cl.clCreateBuffer(P(ctx), (1 << 0) | (1 << 5), init.nbytes, init.ctypes.data_as(P), C.byref(e))
    k = cl.clCreateKernel(P(pr), kn.encode(), C.byref(e))
    for i, m in enumerate((ma, mc)): v = P(m); cl.clSetKernelArg(P(k), i, C.sizeof(v), C.byref(v))
    wg = SZ(0); cl.clGetKernelWorkGroupInfo(P(k), d, 0x11B0, C.sizeof(wg), C.byref(wg), None)
    g = (SZ * 1)(N); l = (SZ * 1)(ls) if ls else None
    r = cl.clEnqueueNDRangeKernel(P(q), P(k), 1, None, g, l, 0, None, None); f = cl.clFinish(P(q))
    out = np.empty_like(init); rr = cl.clEnqueueReadBuffer(P(q), P(mc), 1, 0, init.nbytes, out.ctypes.data_as(P), 0, None, None)
    u, cnt = np.unique(out, return_counts=True)
    print(f"{kn} local={ls or 'drv'} wgmax={wg.value} enq={r} fin={f} read={rr} first8={out[:8].tolist()} last2={out[-2:].tolist()} sentinel_left={int((out == -7).sum())} distinct={len(u)}")
