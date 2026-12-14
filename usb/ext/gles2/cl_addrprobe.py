#!/usr/bin/env python3
"""cl_addrprobe.py: where do r600 rusticl global stores land? One buffer of sentinels, 64 items write i+1 (and variants).
Prints the indices that changed. (Dan 12/14 HD 7570 OpenCL disaggregation.)"""
import ctypes as C, os, sys
import numpy as np
os.environ.setdefault("RUSTICL_ENABLE", "r600")
cl = C.CDLL("libOpenCL.so.1"); P = C.c_void_p; SZ = C.c_size_t
for f in ("clCreateContext", "clCreateCommandQueue", "clCreateProgramWithSource", "clCreateKernel", "clCreateBuffer"): getattr(cl, f).restype = P
cl.clCreateBuffer.argtypes = [P, C.c_uint64, SZ, P, C.POINTER(C.c_int)]; cl.clSetKernelArg.argtypes = [P, C.c_uint, SZ, P]
cl.clEnqueueNDRangeKernel.argtypes = [P, P, C.c_uint, P, C.POINTER(SZ), P, C.c_uint, P, P]
cl.clEnqueueReadBuffer.argtypes = [P, P, C.c_uint, SZ, SZ, P, C.c_uint, P, P]
SRC = b"""__kernel void w(__global float*c){ size_t i=get_global_id(0); c[i]=(float)(i+1); }
__kernel void w0(__global float*c){ if(get_global_id(0)==0) c[0]=42.0f; }
__kernel void wv(__global float4*c){ size_t i=get_global_id(0); c[i]=(float4)(i+1); }
__kernel void wi(__global int*c){ size_t i=get_global_id(0); c[i]=(int)i+1; }"""
n = C.c_uint(0); cl.clGetPlatformIDs(0, None, C.byref(n)); pl = (P * n.value)(); cl.clGetPlatformIDs(n.value, pl, None); d = None
for p in pl:
    nd = C.c_uint(0)
    if cl.clGetDeviceIDs(P(p), C.c_uint64(4), 0, None, C.byref(nd)) or not nd.value: continue
    ds = (P * nd.value)(); cl.clGetDeviceIDs(P(p), C.c_uint64(4), nd.value, ds, None)
    for x in ds:
        b = C.create_string_buffer(128); cl.clGetDeviceInfo(P(x), 0x102B, 128, b, None)
        if b"TURKS" in b.value: d = P(x)
e = C.c_int(0); ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(e)); q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(e))
s = C.c_char_p(SRC); pr = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(s), None, C.byref(e)); print("build", cl.clBuildProgram(P(pr), 1, C.byref(d), None, None, None))
M = 16384
for kn in (sys.argv[1:] or ["w0", "w", "wi", "wv"]):
    init = np.full(M, -7, np.int32 if kn == "wi" else np.float32)
    mc = cl.clCreateBuffer(P(ctx), (1 << 0) | (1 << 5), init.nbytes, init.ctypes.data_as(P), C.byref(e))
    k = cl.clCreateKernel(P(pr), kn.encode(), C.byref(e)); v = P(mc); cl.clSetKernelArg(P(k), 0, C.sizeof(v), C.byref(v))
    g = (SZ * 1)(64); l = (SZ * 1)(64)
    r = cl.clEnqueueNDRangeKernel(P(q), P(k), 1, None, g, l, 0, None, None); f = cl.clFinish(P(q))
    out = np.empty_like(init); rr = cl.clEnqueueReadBuffer(P(q), P(mc), 1, 0, init.nbytes, out.ctypes.data_as(P), 0, None, None)
    ch = np.flatnonzero(out != -7)
    print(f"{kn}: enq={r} fin={f} read={rr} changed={len(ch)} idx[:10]={ch[:10].tolist()} vals[:10]={out[ch[:10]].tolist()}")
