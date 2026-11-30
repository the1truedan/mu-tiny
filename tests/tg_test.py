import time, numpy as np
from tinygrad import Tensor, Device
d = Device[Device.DEFAULT]
print("device", Device.DEFAULT, type(d.renderer).__name__, getattr(d, "arch", "?"), flush=True)
a = Tensor.rand(2048, 2048).realize(); b = Tensor.rand(2048, 2048).realize()
c = (a @ b).numpy()
ok = np.allclose(c, a.numpy() @ b.numpy(), rtol=1e-3, atol=1e-2)
print("matmul matches numpy:", ok, "maxabs", float(np.abs(c - a.numpy() @ b.numpy()).max()), flush=True)
t = time.time()
for _ in range(10): (a @ b).realize()
d.synchronize(); dt = (time.time() - t) / 10
print("RESULT %s ok=%s %.1f GFLOPS" % (type(d.renderer).__name__, ok, 2 * 2048**3 / dt / 1e9), flush=True)
if not ok: raise SystemExit("matmul does not match numpy")
