#!/usr/bin/env python3
"""cl_hangprobe.py ITEMS LOCAL|0 [kernel]: one float4 copy (or add1) dispatch on the r600 rusticl device, checked vs numpy.
One dispatch per process, so a GPU hang costs one step (Dan 12/14 HD 7570 disaggregation). LOCAL 0 = driver picks."""
import ctypes as C, os, sys
import numpy as np
os.environ.setdefault("RUSTICL_ENABLE", "r600")
cl = C.CDLL("libOpenCL.so.1"); P = C.c_void_p; SZ = C.c_size_t
for f in ("clCreateContext", "clCreateCommandQueue", "clCreateProgramWithSource", "clCreateKernel", "clCreateBuffer"): getattr(cl, f).restype = P
cl.clCreateBuffer.argtypes = [P, C.c_uint64, SZ, P, C.POINTER(C.c_int)]; cl.clSetKernelArg.argtypes = [P, C.c_uint, SZ, P]
cl.clEnqueueNDRangeKernel.argtypes = [P, P, C.c_uint, P, C.POINTER(SZ), P, C.c_uint, P, P]
cl.clEnqueueReadBuffer.argtypes = [P, P, C.c_uint, SZ, SZ, P, C.c_uint, P, P]
items, local = int(sys.argv[1]), int(sys.argv[2]); kn = sys.argv[3] if len(sys.argv) > 3 else "copy"
SRC = b"""__kernel void copy(__global const float4*a, __global float4*c){ size_t i=get_global_id(0); c[i]=a[i]; }
__kernel void add1(__global const float*a, __global float*c){ size_t i=get_global_id(0); c[i]=a[i]+1.0f; }"""
n = C.c_uint(0); cl.clGetPlatformIDs(0, None, C.byref(n)); pl = (P * n.value)(); cl.clGetPlatformIDs(n.value, pl, None); d = None
for p in pl:
    nd = C.c_uint(0)
    if cl.clGetDeviceIDs(P(p), C.c_uint64(4), 0, None, C.byref(nd)) or not nd.value: continue
    ds = (P * nd.value)(); cl.clGetDeviceIDs(P(p), C.c_uint64(4), nd.value, ds, None)
    for x in ds:
        b = C.create_string_buffer(128); cl.clGetDeviceInfo(P(x), 0x102B, 128, b, None)
        if b"TURKS" in b.value: d = P(x)
if d is None: print("NO_DEVICE"); sys.exit(3)
e = C.c_int(0); ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(e)); q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(e))
s = C.c_char_p(SRC); pr = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(s), None, C.byref(e))
if cl.clBuildProgram(P(pr), 1, C.byref(d), None, None, None): print("BUILD_FAIL"); sys.exit(2)
w = 4 if kn == "copy" else 1; a = np.random.rand(items * w).astype(np.float32)
ma = cl.clCreateBuffer(P(ctx), (1 << 2) | (1 << 5), a.nbytes, a.ctypes.data_as(P), C.byref(e)); mc = cl.clCreateBuffer(P(ctx), 1 << 1, a.nbytes, None, C.byref(e))
k = cl.clCreateKernel(P(pr), kn.encode(), C.byref(e))
for i, m in enumerate((ma, mc)): v = P(m); cl.clSetKernelArg(P(k), i, C.sizeof(v), C.byref(v))
g = (SZ * 1)(items); l = (SZ * 1)(local) if local else None
r = cl.clEnqueueNDRangeKernel(P(q), P(k), 1, None, g, l, 0, None, None); f = cl.clFinish(P(q))
out = np.empty_like(a); rr = cl.clEnqueueReadBuffer(P(q), P(mc), 1, 0, a.nbytes, out.ctypes.data_as(P), 0, None, None)
ref = a if kn == "copy" else a + 1
ok = rr == 0 and np.array_equal(out, ref)
print(f"PROBE {kn} items={items} local={local or 'driver'} enqueue={r} finish={f} read={rr} {'OK' if ok else 'BAD'}" + ("" if ok else f" matching {int((out == ref).sum())}/{a.size}"))
