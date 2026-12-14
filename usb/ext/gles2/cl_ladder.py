#!/usr/bin/env python3
"""cl_ladder.py: take one OpenCL GPU apart step by step (Dan 12/14 "disaggregate, mate. see what this little gpu can do").
Each rung checks every error code and checks results against numpy, so a rung that returns early or skips work shows as BAD,
never as a fast number. Built for the Dell 3668's Radeon HD 7570 (TeraScale 2, Mesa rusticl on r600), where
mu_cl_kernels.py reported impossible GFLOPS with wrong results.

  RUSTICL_ENABLE=r600 python3 cl_ladder.py [device-substring]     (default: first GPU whose name has "TURKS" or "AMD")
Rungs: 0 device limits; 1 copy (GB/s); 2 FMA chain per item (peak GFLOPS, no memory); 3 naive matmul 1-D index;
4 naive matmul 2-D, driver local size; 5 naive 2-D, 8x8 groups; 6 naive 2-D, 16x16 groups; 7 tiled 8x8 local memory;
8 float4 naive matmul (TeraScale is VLIW5: vector math may fill its slots).
"""
import ctypes as C, os, sys, time
import numpy as np
os.environ.setdefault("RUSTICL_ENABLE", "r600")
cl = C.CDLL("libOpenCL.so.1"); P = C.c_void_p; SZ = C.c_size_t
for f in ("clCreateContext", "clCreateCommandQueue", "clCreateProgramWithSource", "clCreateKernel", "clCreateBuffer"):
    getattr(cl, f).restype = P
cl.clCreateBuffer.argtypes = [P, C.c_uint64, SZ, P, C.POINTER(C.c_int)]
cl.clSetKernelArg.argtypes = [P, C.c_uint, SZ, P]
cl.clEnqueueNDRangeKernel.argtypes = [P, P, C.c_uint, P, C.POINTER(SZ), P, C.c_uint, P, P]
cl.clEnqueueReadBuffer.argtypes = [P, P, C.c_uint, SZ, SZ, P, C.c_uint, P, P]
cl.clEnqueueWriteBuffer.argtypes = [P, P, C.c_uint, SZ, SZ, P, C.c_uint, P, P]
cl.clGetDeviceInfo.argtypes = [P, C.c_uint, SZ, P, P]
cl.clGetProgramBuildInfo.argtypes = [P, P, C.c_uint, SZ, P, P]
cl.clGetKernelWorkGroupInfo.argtypes = [P, P, C.c_uint, SZ, P, P]

SRC = b"""
__kernel void copy(__global const float4*a, __global float4*c){ size_t i=get_global_id(0); c[i]=a[i]; }
__kernel void fma_chain(__global float*c, float s){          // 2 x 256 x 4 FLOPs per item, no memory until the end
  size_t i=get_global_id(0); float4 x=(float4)(i*1e-6f, 1.0f, 2.0f, 3.0f), y=(float4)(s, s*0.5f, s*0.25f, s*0.125f);
  for(int k=0;k<256;k++){ x=mad(x,y,(float4)(0.999f)); }
  c[i]=x.x+x.y+x.z+x.w; }
__kernel void mm1d(__global const float*a, __global const float*b, __global float*c, int n){
  int g=get_global_id(0), r=g/n, col=g%n; float s=0; for(int k=0;k<n;k++) s+=a[r*n+k]*b[k*n+col]; c[g]=s; }
__kernel void mm2d(__global const float*a, __global const float*b, __global float*c, int n){
  int r=get_global_id(1), col=get_global_id(0); float s=0; for(int k=0;k<n;k++) s+=a[r*n+k]*b[k*n+col]; c[r*n+col]=s; }
__kernel void mmt8(__global const float*a, __global const float*b, __global float*c, int n){
  __local float As[8][8], Bs[8][8]; int lr=get_local_id(1), lc=get_local_id(0), r=get_global_id(1), col=get_global_id(0); float s=0;
  for(int t=0;t<n;t+=8){ As[lr][lc]=a[r*n+t+lc]; Bs[lr][lc]=b[(t+lr)*n+col]; barrier(CLK_LOCAL_MEM_FENCE);
    for(int k=0;k<8;k++) s+=As[lr][k]*Bs[k][lc]; barrier(CLK_LOCAL_MEM_FENCE); }
  c[r*n+col]=s; }
__kernel void mmf4(__global const float*a, __global const float4*b, __global float4*c, int n){   // 4 columns per item
  int r=get_global_id(1), c4=get_global_id(0), n4=n/4; float4 s=(float4)(0); for(int k=0;k<n;k++) s=mad((float4)(a[r*n+k]), b[k*n4+c4], s); c[r*n4+c4]=s; }
"""

def die(msg): print("LADDER_FAIL " + msg, flush=True); sys.exit(1)

def info(d, p, kind):
    b = C.create_string_buffer(256); cl.clGetDeviceInfo(d, p, 256, b, None)
    if kind == "s": return b.value.decode(errors="replace")
    return int.from_bytes(b.raw[:8], "little") & ((1 << (8 * {"u": 4, "q": 8}[kind])) - 1)

def main():
    want = sys.argv[1].lower() if len(sys.argv) > 1 else None
    n = C.c_uint(0); cl.clGetPlatformIDs(0, None, C.byref(n)); pl = (P * max(n.value, 1))(); cl.clGetPlatformIDs(n.value, pl, None)
    dev = None
    for p in pl[:n.value]:
        nd = C.c_uint(0)
        if cl.clGetDeviceIDs(P(p), C.c_uint64(1 << 2), 0, None, C.byref(nd)) or not nd.value: continue
        ds = (P * nd.value)(); cl.clGetDeviceIDs(P(p), C.c_uint64(1 << 2), nd.value, ds, None)
        for d in ds:
            nm = info(d, 0x102B, "s")
            if (want and want in nm.lower()) or (not want and ("TURKS" in nm or "AMD" in nm)): dev, name = d, nm; break
        if dev: break
    if not dev: die("no matching OpenCL GPU (set RUSTICL_ENABLE=r600?)")
    cu, clk, wg = info(dev, 0x1002, "u"), info(dev, 0x100C, "u"), info(dev, 0x1004, "q")
    lmem, gmem, alloc = info(dev, 0x1023, "q"), info(dev, 0x101F, "q"), info(dev, 0x1010, "q")
    print(f"RUNG0 {name} | {info(dev, 0x102F, 's')} | CUs {cu} @ {clk} MHz | max work-group {wg} | local mem {lmem // 1024} KB | "
          f"global {gmem >> 20} MB, max alloc {alloc >> 20} MB", flush=True)
    err = C.c_int(0); d = P(dev)
    ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(err)) or die(f"context err {err.value}")
    q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(err)) or die(f"queue err {err.value}")
    src = C.c_char_p(SRC); prog = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(src), None, C.byref(err))
    if cl.clBuildProgram(P(prog), 1, C.byref(d), None, None, None):
        log = C.create_string_buffer(6000); cl.clGetProgramBuildInfo(P(prog), d, 0x1183, 6000, log, None)
        die("build: " + log.value.decode(errors="replace")[:600])

    def buf(arr=None, nbytes=None):
        e = C.c_int(0)
        m = (cl.clCreateBuffer(P(ctx), (1 << 2) | (1 << 5), arr.nbytes, arr.ctypes.data_as(P), C.byref(e)) if arr is not None
             else cl.clCreateBuffer(P(ctx), 1 << 1, nbytes, None, C.byref(e)))
        if e.value or not m: die(f"buffer err {e.value}")
        return m

    def kern(kn, args):
        e = C.c_int(0); k = cl.clCreateKernel(P(prog), kn.encode(), C.byref(e))
        if e.value: die(f"kernel {kn} err {e.value}")
        for i, a in enumerate(args):
            if isinstance(a, int) and a < (1 << 31) and not isinstance(a, bool) and i in kern.ints: v = C.c_int(a)
            elif isinstance(a, float): v = C.c_float(a)
            else: v = P(a)
            r = cl.clSetKernelArg(P(k), i, C.sizeof(v), C.byref(v))
            if r: die(f"setarg {kn}[{i}] err {r}")
        return k
    kern.ints = set()

    def run(k, gs, ls=None, reps=3):
        g = (SZ * len(gs))(*gs); l = (SZ * len(ls))(*ls) if ls else None
        def go():
            r = cl.clEnqueueNDRangeKernel(P(q), P(k), len(gs), None, g, l, 0, None, None)
            if r: raise RuntimeError(f"enqueue err {r}")
            r = cl.clFinish(P(q))
            if r: raise RuntimeError(f"finish err {r}")
        go(); t = time.time()
        for _ in range(reps): go()
        return (time.time() - t) / reps

    def read(m, like):
        out = np.empty_like(like); r = cl.clEnqueueReadBuffer(P(q), P(m), 1, 0, out.nbytes, out.ctypes.data_as(P), 0, None, None)
        if r: raise RuntimeError(f"read err {r}")
        return out

    def wgmax(k):
        v = SZ(0); cl.clGetKernelWorkGroupInfo(P(k), d, 0x11B0, C.sizeof(v), C.byref(v), None); return v.value

    # rung 1: copy
    N = 8 << 20; a = np.random.rand(N).astype(np.float32); ma, mc = buf(a), buf(nbytes=a.nbytes)
    k = kern("copy", [ma, mc]); dt = run(k, (N // 4,), None, 5); ok = np.array_equal(read(mc, a), a)
    print(f"RUNG1 copy 32 MB: {2 * a.nbytes / dt / 1e9:.1f} GB/s {'OK' if ok else 'BAD'}", flush=True)
    # rung 2: FMA chain (peak)
    M = 1 << 20; s = 0.7; mc2 = buf(nbytes=M * 4); kern.ints = set(); k = kern("fma_chain", [mc2, s])
    try:
        dt = run(k, (M,), None, 5); got = read(mc2, np.empty(M, np.float32))
        x = np.stack([np.arange(M, dtype=np.float32) * np.float32(1e-6), np.ones(M, np.float32), np.full(M, 2, np.float32), np.full(M, 3, np.float32)], 1)
        y = np.array([s, s * .5, s * .25, s * .125], np.float32)
        for _ in range(256): x = x * y + np.float32(0.999)
        ok = np.allclose(got, x.sum(1), rtol=1e-3)
        print(f"RUNG2 fma_chain 1M items x 2048 FLOPs: {M * 2048 / dt / 1e9:.1f} GFLOPS {'OK' if ok else 'BAD'} (kernel max wg {wgmax(k)})", flush=True)
    except Exception as e: print(f"RUNG2 fma_chain FAIL {e}", flush=True)
    # rungs 3-8: matmul
    for n in (256, 512, 1024):
        A = np.random.rand(n, n).astype(np.float32); B = np.random.rand(n, n).astype(np.float32); R = A @ B
        mA, mB, mC = buf(A), buf(B), buf(nbytes=A.nbytes); kern.ints = {3}
        for rung, kn, gs, ls in ((3, "mm1d", (n * n,), None), (4, "mm2d", (n, n), None), (5, "mm2d", (n, n), (8, 8)),
                                 (6, "mm2d", (n, n), (16, 16)), (7, "mmt8", (n, n), (8, 8)), (8, "mmf4", (n // 4, n), None)):
            k = kern(kn, [mA, mB, mC, n]); tag = f"RUNG{rung} {kn} n={n} local={ls or 'driver'}"
            try:
                dt = run(k, gs, ls, 2 if n >= 1024 else 3); out = read(mC, A)
                bad = np.abs(out - R) > (1e-2 + 1e-3 * np.abs(R)); nb = int(bad.sum())
                where = "" if not nb else f", first bad row {int(np.argwhere(bad)[0][0])} col {int(np.argwhere(bad)[0][1])}, zeros {int((out == 0).sum())}"
                print(f"{tag}: {2 * n ** 3 / dt / 1e9:.1f} GFLOPS {'OK' if not nb else f'BAD {nb}/{n * n}{where}'} ({dt * 1e3:.1f} ms, kernel max wg {wgmax(k)})", flush=True)
            except Exception as e: print(f"{tag}: FAIL {e} (kernel max wg {wgmax(k)})", flush=True)
            cl.clEnqueueWriteBuffer(P(q), P(mC), 1, 0, A.nbytes, np.zeros_like(A).ctypes.data_as(P), 0, None, None)
    print("LADDER_DONE", flush=True)

main()
