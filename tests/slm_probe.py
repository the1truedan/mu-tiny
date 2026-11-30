"""slm_probe.py: which kernels need shader local memory (SLM), and are the results right?  DEV=NV:NAK python slm_probe.py
Records the SLM each compiled program asks for, then checks every result against numpy. Exits 1 on any mismatch, or if no spill
kernel asked for SLM (then the SLM>0 path was not tested). Order matters: zero first, spill, zero again, so the buffer has to grow
and a zero-SLM launch has to follow a nonzero one."""
import sys, numpy as np
import tinygrad.runtime.ops_nv as nv
from tinygrad import Tensor, TinyJit, UOp
from tinygrad.uop.ops import KernelInfo
from tinygrad.codegen.opt import Opt, OptOps
seen, smem, _init = [], [], nv.NVProgramData.__init__
def init(self, dev, obj):
  _init(self, dev, obj); i = nv.mesa.struct_nak_shader_info.from_buffer_copy(obj.lib); seen.append((obj.name, self.slm)); smem.append(i.cs.smem_size)
nv.NVProgramData.__init__ = init
bad, slm_by, smem_by = [], {}, {}
def check(name, got, want, tol=1e-3):
  got, want = np.asarray(got), np.asarray(want); ok = bool(np.allclose(got, want, rtol=tol, atol=tol))
  slm_by[name] = max([s for _, s in seen], default=None); n = len(seen); sm = max(smem[len(smem)-n:], default=None) if n else None; smem_by[name] = sm; seen.clear()
  print(f"{'ok  ' if ok else 'FAIL'} {name:22s} programs {n:3d} max SLM {slm_by[name]} smem {sm}", flush=True)
  if not ok: bad.append(name)
def case(name, f):
  try: check(name, *f())
  except Exception as e: seen.clear(); bad.append(name); print(f"FAIL {name:22s} {type(e).__name__}: {str(e)[:140]}", flush=True)
rng = np.random.default_rng(0)
def zero():
  a = rng.random((1024,), dtype=np.float32); return (Tensor(a) + 1).numpy(), a + 1
def shared():   # a reduce; must use shared memory (checked at the end), or that path was not tested
  a = rng.random((64, 256), dtype=np.float32)
  return Tensor(a).sum(axis=1).numpy(), a.sum(1)
def matmul():
  a, b = rng.random((512, 512), dtype=np.float32), rng.random((512, 512), dtype=np.float32); return (Tensor(a) @ Tensor(b)).numpy(), a @ b
def chained():
  @TinyJit
  def f(x):
    for i in range(24): x = (x * 1.01 + i).contiguous()
    return x.realize()
  a = rng.random((4096,), dtype=np.float32); w = a.copy()
  for i in range(24): w = w * np.float32(1.01) + np.float32(i)
  for _ in range(5): out = f(Tensor(a).realize()).numpy()
  return out, w
def spill(K):   # K values loaded and all still needed at the end: more than the register file, so the compiler must spill
  def g():
    N = 64; a = rng.random((N, K), dtype=np.float32)
    def kern(C, A):
      i = UOp.range(N, 0); xs = [A[i, k] for k in range(K)]
      acc = xs[0]
      for x in xs[1:]: acc = (acc * 0.5 + x).sin()
      for x in reversed(xs): acc = (acc * 0.5 - x).sin()
      return C[i].store(acc).end(i).sink(arg=KernelInfo(name=f"spill_{K}", opts_to_apply=()))
    out = Tensor.empty(N).custom_kernel(Tensor(a).realize(), fxn=kern)[0].numpy()
    acc = a[:, 0]
    for k in range(1, K): acc = np.sin(acc * 0.5 + a[:, k])
    for k in reversed(range(K)): acc = np.sin(acc * 0.5 - a[:, k])
    return out, acc
  return g
for n, f in (("zero", zero), ("sum", shared), ("matmul", matmul), ("chained_jit", chained), ("spill_100", spill(100)), ("spill_400", spill(400)),
             ("zero_after_spill", zero), ("spill_800", spill(800)), ("chained_after_spill", chained)): case(n, f)
spilled = any((slm_by.get(f"spill_{k}") or 0) > 0 for k in (400, 800))
if not spilled: bad.append("no spill kernel used SLM")
if not (smem_by.get("sum") or 0) > 0: bad.append("the reduce used no shared memory")
print("max shared memory", max(smem, default=0)); print("SLM_PROBE", "FAIL " + ", ".join(bad) if bad else "OK", slm_by, flush=True); sys.exit(1 if bad else 0)
