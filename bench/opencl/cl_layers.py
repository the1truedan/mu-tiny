#!/usr/bin/env python3
# cl_layers.py: disaggregate an OpenCL matmul number (Dan 12/11). Per OpenCL GPU: device facts, raw FMA peak,
# naive matmul, the kit's 16x16 tiled matmul (mu_cl_probe.py), and a register-blocked 64x64 matmul (4x4 per work-item).
# Every matmul is checked against numpy. Plain ctypes on the ICD loader, like mu_cl_probe.py.
import ctypes as C, json, os, sys, time
import numpy as np
os.environ.setdefault("RUSTICL_ENABLE", "iris,radeonsi,nouveau,r600")
cl = None
for lib in ("libOpenCL.so.1", "libOpenCL.so"):
    try: cl = C.CDLL(lib); break
    except OSError: pass
if cl is None: sys.exit("no libOpenCL")
P = C.c_void_p
for f in ("clCreateContext", "clCreateCommandQueue", "clCreateProgramWithSource", "clCreateKernel", "clCreateBuffer"):
    getattr(cl, f).restype = P
cl.clCreateBuffer.argtypes = [P, C.c_uint64, C.c_size_t, P, C.POINTER(C.c_int)]
cl.clSetKernelArg.argtypes = [P, C.c_uint, C.c_size_t, P]
cl.clEnqueueNDRangeKernel.argtypes = [P, P, C.c_uint, P, C.POINTER(C.c_size_t), P, C.c_uint, P, P]
cl.clEnqueueReadBuffer.argtypes = [P, P, C.c_uint, C.c_size_t, C.c_size_t, P, C.c_uint, P, P]
cl.clGetDeviceInfo.argtypes = [P, C.c_uint, C.c_size_t, P, P]
cl.clGetProgramBuildInfo.argtypes = [P, P, C.c_uint, C.c_size_t, P, P]

SRC = b"""
#define T 16
__kernel void peak(__global float *o, float s) {      // 16 independent FMA chains x 256 iters x 8 = 32768 FMA per work-item
  float a0=s,a1=s+1,a2=s+2,a3=s+3,a4=s+4,a5=s+5,a6=s+6,a7=s+7,a8=s+8,a9=s+9,a10=s+10,a11=s+11,a12=s+12,a13=s+13,a14=s+14,a15=s+15;
  float m = 0.999f, c = 0.001f;
  for (int i = 0; i < 256; i++) {
  #define F a0=mad(a0,m,c);a1=mad(a1,m,c);a2=mad(a2,m,c);a3=mad(a3,m,c);a4=mad(a4,m,c);a5=mad(a5,m,c);a6=mad(a6,m,c);a7=mad(a7,m,c);a8=mad(a8,m,c);a9=mad(a9,m,c);a10=mad(a10,m,c);a11=mad(a11,m,c);a12=mad(a12,m,c);a13=mad(a13,m,c);a14=mad(a14,m,c);a15=mad(a15,m,c);
    F F F F F F F F }
  o[get_global_id(0)] = a0+a1+a2+a3+a4+a5+a6+a7+a8+a9+a10+a11+a12+a13+a14+a15; }
__kernel void naive(__global const float*a, __global const float*b, __global float*c, int n){
  int j = get_global_id(0), i = get_global_id(1); float s = 0.0f;
  for (int k = 0; k < n; k++) s += a[i*n+k] * b[k*n+j];
  c[i*n+j] = s; }
__kernel void tiled(__global const float*a, __global const float*b, __global float*c, int n){
  __local float As[T][T], Bs[T][T];
  int tx = get_local_id(0), ty = get_local_id(1), j = get_global_id(0), i = get_global_id(1); float s = 0.0f;
  for (int t = 0; t < n; t += T) {
    As[ty][tx] = a[i*n + t + tx]; Bs[ty][tx] = b[(t+ty)*n + j];
    barrier(CLK_LOCAL_MEM_FENCE);
    for (int k = 0; k < T; k++) s += As[ty][k] * Bs[k][tx];
    barrier(CLK_LOCAL_MEM_FENCE); }
  c[i*n+j] = s; }
#define TS 64
#define TSK 16
#define WPT 4
#define RTS 16
__kernel __attribute__((reqd_work_group_size(16,16,1)))
void reg4(__global const float*A, __global const float*B, __global float*Cm, int n){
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
    buf = C.create_string_buffer(256); cl.clGetDeviceInfo(dev, key, 256, buf, None)
    if kind == "str": return buf.value.decode(errors="replace").strip()
    return C.cast(buf, C.POINTER(C.c_uint64 if kind == "u64" else C.c_uint)).contents.value

def setargs(k, args):
    for i, a in enumerate(args):
        if isinstance(a, P): cl.clSetKernelArg(P(k), i, C.sizeof(P), C.byref(a)); continue
        if isinstance(a, int): v = C.c_int(a); cl.clSetKernelArg(P(k), i, C.sizeof(v), C.byref(v))
        elif isinstance(a, float): v = C.c_float(a); cl.clSetKernelArg(P(k), i, C.sizeof(v), C.byref(v))

def timed(q, k, gs, ls, reps):
    g = (C.c_size_t * len(gs))(*gs); l = (C.c_size_t * len(ls))(*ls) if ls else None
    def go():
        r = cl.clEnqueueNDRangeKernel(P(q), P(k), len(gs), None, g, l, 0, None, None)
        if r != 0: raise RuntimeError(f"enqueue {r}")
    go(); cl.clFinish(P(q))                      # warm-up (first launch compiles/uploads)
    t = time.perf_counter()
    for _ in range(reps): go()
    cl.clFinish(P(q))
    return (time.perf_counter() - t) / reps

def run(dev, sizes):
    err = C.c_int(0); d = P(dev)
    ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(err))
    q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(err))
    src = C.c_char_p(SRC); prog = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(src), None, C.byref(err))
    if cl.clBuildProgram(P(prog), 1, C.byref(d), b"-cl-mad-enable", None, None) != 0:
        log = C.create_string_buffer(4000); cl.clGetProgramBuildInfo(P(prog), d, 0x1183, 4000, log, None)
        return {"error": "build failed: " + log.value.decode(errors="replace")[:600]}
    out = {}
    cu = info(dev, 0x1002, "u32")
    k = cl.clCreateKernel(P(prog), b"peak", C.byref(err)); nwi = max(cu * 4096, int(os.environ.get("NWI", "262144")))
    ob = cl.clCreateBuffer(P(ctx), 1 << 1, nwi * 4, None, C.byref(err)); setargs(k, [P(ob), 1.0])
    dt = timed(q, k, [nwi], [64], 5); out["fma_peak_gflops"] = round(nwi * 32768 * 2 / dt / 1e9, 1)
    for n in sizes:
        a = np.random.rand(n, n).astype(np.float32); b = np.random.rand(n, n).astype(np.float32); ref = a @ b
        res = np.empty_like(a); nb = a.nbytes; RO = (1 << 2) | (1 << 5)
        A = cl.clCreateBuffer(P(ctx), RO, nb, a.ctypes.data_as(P), C.byref(err)); B = cl.clCreateBuffer(P(ctx), RO, nb, b.ctypes.data_as(P), C.byref(err))
        Cb = cl.clCreateBuffer(P(ctx), 1 << 1, nb, None, C.byref(err))
        for name, gs, ls in (("naive", [n, n], [16, 16]), ("tiled16_kit", [n, n], [16, 16]), ("reg4x4_64", [n // 4, n // 4], [16, 16])):
            if name == "naive" and n > 1024: continue
            kk = cl.clCreateKernel(P(prog), {"naive": b"naive", "tiled16_kit": b"tiled", "reg4x4_64": b"reg4"}[name], C.byref(err))
            setargs(kk, [P(A), P(B), P(Cb), n])
            try:
                dt = timed(q, kk, gs, ls, 3 if n > 1024 else 5)
                cl.clEnqueueReadBuffer(P(q), P(Cb), 1, 0, nb, res.ctypes.data_as(P), 0, None, None)
                out[f"{name}_{n}"] = f"{2 * n**3 / dt / 1e9:.1f} {'OK' if np.allclose(res, ref, rtol=1e-3, atol=1e-2) else 'WRONG'}"
            except Exception as e: out[f"{name}_{n}"] = f"fail {e}"
    return out

GPU = C.c_uint64((1 << 2) | (1 << 4))
nplat = C.c_uint(0); cl.clGetPlatformIDs(0, None, C.byref(nplat))
plats = (P * max(nplat.value, 1))(); cl.clGetPlatformIDs(nplat.value, plats, None)
sizes = [int(x) for x in os.environ.get("SIZES", "1024,2048").split(",")]
for pl in plats[:nplat.value]:
    nd = C.c_uint(0)
    if cl.clGetDeviceIDs(P(pl), GPU, 0, None, C.byref(nd)) != 0 or nd.value == 0: continue
    devs = (P * nd.value)(); cl.clGetDeviceIDs(P(pl), GPU, nd.value, devs, None)
    for dv in devs:
        r = {"name": info(dv, 0x102B), "driver": info(dv, 0x102D), "version": info(dv, 0x102F),
             "compute_units": info(dv, 0x1002, "u32"), "max_clock_mhz": info(dv, 0x100C, "u32"),
             "local_mem_kb": info(dv, 0x1023, "u64") // 1024}
        if "llvmpipe" in r["name"]: continue
        try: r.update(run(dv, sizes))
        except Exception as e: r["error"] = str(e)[:200]
        print(json.dumps(r), flush=True)
