#!/usr/bin/env python3
# mu_vram_test.py (Dan 12/13): VRAM pattern test on an OpenCL GPU (Mesa rusticl: nouveau, iris, radeonsi), no vendor driver.
# Fills as many 64 MiB buffers as asked (default 85% of the card's memory), writes a pattern into ALL of them on the GPU,
# then checks ALL of them on the GPU, so each chunk sits in memory while the others are written (catches stuck bits,
# address lines that alias, and decay). Patterns: 0s, 1s, 0xAA/0x55 checkerboards, address, ~address, address^random.
# Then a host round trip (random data, write over PCIe, read back) on every chunk. One JSON line per pass, one summary.
# Placement (VRAM vs system-RAM GART) is the driver's choice; the summary says how much was allocated, not where it landed.
# Usage: python3 mu_vram_test.py [--mib N] [--rounds R] [--vendor NVIDIA]   (needs py3-numpy opencl mesa-rusticl)
import ctypes as C, json, os, sys, time, argparse
import numpy as np

ap = argparse.ArgumentParser(); ap.add_argument("--mib", type=int, default=0); ap.add_argument("--rounds", type=int, default=2)
ap.add_argument("--vendor", default="NVIDIA"); A = ap.parse_args()
os.environ.setdefault("RUSTICL_ENABLE", "iris,radeonsi,nouveau,r600")
cl = None
for lib in ("libOpenCL.so.1", "libOpenCL.so"):
    try:
        cl = C.CDLL(lib); break
    except OSError:
        pass
if cl is None:
    print(json.dumps({"error": "no OpenCL library (apk add opencl mesa-rusticl)"})); sys.exit(2)
P = C.c_void_p; U32 = C.c_uint32
for f in ("clCreateContext", "clCreateCommandQueue", "clCreateProgramWithSource", "clCreateKernel", "clCreateBuffer"):
    getattr(cl, f).restype = P
cl.clCreateBuffer.argtypes = [P, C.c_uint64, C.c_size_t, P, C.POINTER(C.c_int)]
cl.clSetKernelArg.argtypes = [P, C.c_uint, C.c_size_t, P]
cl.clEnqueueNDRangeKernel.argtypes = [P, P, C.c_uint, P, C.POINTER(C.c_size_t), P, C.c_uint, P, P]
cl.clEnqueueReadBuffer.argtypes = [P, P, C.c_uint, C.c_size_t, C.c_size_t, P, C.c_uint, P, P]
cl.clEnqueueWriteBuffer.argtypes = [P, P, C.c_uint, C.c_size_t, C.c_size_t, P, C.c_uint, P, P]
cl.clGetDeviceInfo.argtypes = [P, C.c_uint, C.c_size_t, P, P]
cl.clReleaseMemObject.argtypes = [P]
VEND = {0x10DE: "NVIDIA", 0x1002: "AMD", 0x8086: "INTEL"}

SRC = b"""
__kernel void fill(__global uint*v, uint base, uint seed, uint mul){
  uint i = get_global_id(0); uint a = base + i; v[i] = (a*mul) ^ seed; }
__kernel void check(__global const uint*v, uint base, uint seed, uint mul, __global volatile uint*err){
  uint i = get_global_id(0); uint a = base + i; uint e = (a*mul) ^ seed; uint g = v[i];
  if (g != e) { uint n = atomic_inc(&err[0]); if (n == 0) { err[1] = a; err[2] = g; err[3] = e; } } }
"""

def dinfo(dev, key, kind):
    buf = C.create_string_buffer(256); cl.clGetDeviceInfo(dev, key, 256, buf, None)
    if kind == "str": return buf.value.decode(errors="replace").strip()
    return C.cast(buf, C.POINTER(C.c_uint64 if kind == "u64" else C.c_uint)).contents.value

def find_dev():
    n = C.c_uint(0); cl.clGetPlatformIDs(0, None, C.byref(n)); pl = (P * max(n.value, 1))(); cl.clGetPlatformIDs(n.value, pl, None)
    for p in pl[:n.value]:
        nd = C.c_uint(0)
        if cl.clGetDeviceIDs(P(p), C.c_uint64((1 << 2) | (1 << 4)), 0, None, C.byref(nd)) != 0 or nd.value == 0: continue
        ds = (P * nd.value)(); cl.clGetDeviceIDs(P(p), C.c_uint64((1 << 2) | (1 << 4)), nd.value, ds, None)
        for d in ds:
            if VEND.get(dinfo(d, 0x1001, "u32"), "OTHER") == A.vendor: return d
    return None

def gpu_temp():
    try:
        for h in os.listdir("/sys/class/hwmon"):
            if open(f"/sys/class/hwmon/{h}/name").read().strip() == "nouveau":
                return int(open(f"/sys/class/hwmon/{h}/temp1_input").read()) // 1000
    except OSError:
        pass
    return None

dev = find_dev()
if dev is None:
    print(json.dumps({"error": f"no {A.vendor} OpenCL GPU"})); sys.exit(2)
total = dinfo(dev, 0x101F, "u64"); name = dinfo(dev, 0x102B, "str")
CH = 64 << 20; WORDS = CH // 4
want = (A.mib << 20) if A.mib else int(total * 0.85)
err = C.c_int(0); d = P(dev)
ctx = cl.clCreateContext(None, 1, C.byref(d), None, None, C.byref(err))
q = cl.clCreateCommandQueue(P(ctx), d, C.c_uint64(0), C.byref(err))
src = C.c_char_p(SRC); prog = cl.clCreateProgramWithSource(P(ctx), 1, C.byref(src), None, C.byref(err))
if cl.clBuildProgram(P(prog), 1, C.byref(d), None, None, None) != 0:
    print(json.dumps({"error": "kernel build failed"})); sys.exit(2)
kf = cl.clCreateKernel(P(prog), b"fill", C.byref(err)); kc = cl.clCreateKernel(P(prog), b"check", C.byref(err))
eb = cl.clCreateBuffer(P(ctx), 1 << 0, 16, None, C.byref(err))  # READ_WRITE, 4 uints
gs = (C.c_size_t * 1)(WORDS); ls = (C.c_size_t * 1)(256)

def setargs(k, buf, base, seed, mul, witherr):
    m = P(buf); cl.clSetKernelArg(P(k), 0, C.sizeof(P), C.byref(m))
    for i, v in enumerate((base, seed, mul), 1):
        x = U32(v & 0xFFFFFFFF); cl.clSetKernelArg(P(k), i, 4, C.byref(x))
    if witherr:
        e = P(eb); cl.clSetKernelArg(P(k), 4, C.sizeof(P), C.byref(e))

def run(k):
    r = cl.clEnqueueNDRangeKernel(P(q), P(k), 1, None, gs, ls, 0, None, None)
    if r != 0: raise RuntimeError(f"enqueue failed {r}")

# allocate and touch each chunk; stop at the first chunk the driver refuses
bufs = []; t0 = time.time()
while len(bufs) * CH < want:
    b = cl.clCreateBuffer(P(ctx), 1 << 0, CH, None, C.byref(err))
    if err.value != 0 or not b: break
    try:
        setargs(kf, b, len(bufs) * WORDS, 0, 0, False); run(kf)
        if cl.clFinish(P(q)) != 0: raise RuntimeError("finish failed")
    except RuntimeError:
        cl.clReleaseMemObject(P(b)); break
    bufs.append(b)
mib = len(bufs) * 64
print(json.dumps({"gpu": name, "card_mib": total >> 20, "allocated_mib": mib, "chunks": len(bufs), "temp_c": gpu_temp()}), flush=True)
if not bufs: sys.exit(2)

rng = np.random.default_rng(1213)
PATS = [("zeros", 0, 0), ("ones", 0xFFFFFFFF, 0), ("aa", 0xAAAAAAAA, 0), ("55", 0x55555555, 0),
        ("addr", 0, 1), ("naddr", 0xFFFFFFFF, 1), ("addr_xor_rand", int(rng.integers(1, 2**32)), 1)]
bad_total = 0; zero = (U32 * 4)()
for rd in range(A.rounds):
    for pname, seed, mul in PATS:
        t = time.time()
        for i, b in enumerate(bufs):
            setargs(kf, b, i * WORDS, seed, mul, False); run(kf)
        cl.clFinish(P(q))
        bad = 0; first = None
        for i, b in enumerate(bufs):
            cl.clEnqueueWriteBuffer(P(q), P(eb), 1, 0, 16, C.cast(zero, P), 0, None, None)
            setargs(kc, b, i * WORDS, seed, mul, True); run(kc)
            out = (U32 * 4)(); cl.clEnqueueReadBuffer(P(q), P(eb), 1, 0, 16, C.cast(out, P), 0, None, None)
            if out[0]:
                bad += out[0]
                if first is None: first = {"chunk": i, "byte_offset": out[1] * 4, "got": hex(out[2]), "want": hex(out[3])}
        bad_total += bad
        dt = time.time() - t
        print(json.dumps({"round": rd + 1, "pattern": pname, "bad_words": bad, "first_bad": first,
                          "gb_s": round(2 * mib / 1024 / dt, 1), "temp_c": gpu_temp()}), flush=True)
# host round trip over PCIe on every chunk
bad = 0; first = None; t = time.time()
for i, b in enumerate(bufs):
    h = rng.integers(0, 2**32, WORDS, dtype=np.uint32); back = np.empty_like(h)
    cl.clEnqueueWriteBuffer(P(q), P(b), 1, 0, CH, h.ctypes.data_as(P), 0, None, None)
    cl.clEnqueueReadBuffer(P(q), P(b), 1, 0, CH, back.ctypes.data_as(P), 0, None, None)
    ne = int(np.count_nonzero(h != back)); bad += ne
    if ne and first is None:
        j = int(np.flatnonzero(h != back)[0]); first = {"chunk": i, "byte_offset": j * 4, "got": hex(int(back[j])), "want": hex(int(h[j]))}
bad_total += bad
print(json.dumps({"pattern": "host_roundtrip_random", "bad_words": bad, "first_bad": first, "s": round(time.time() - t, 1)}), flush=True)
print(json.dumps({"RESULT": "PASS" if bad_total == 0 else "FAIL", "allocated_mib": mib, "card_mib": total >> 20,
                  "rounds": A.rounds, "bad_words_total": bad_total, "wall_s": round(time.time() - t0, 1), "temp_c": gpu_temp()}), flush=True)
sys.exit(0 if bad_total == 0 else 1)
