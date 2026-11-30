import time, json, numpy as np
from tinygrad import Tensor, TinyJit, Device
from tinygrad.nn.onnx import OnnxRunner
print("device", Device.DEFAULT, type(Device[Device.DEFAULT].renderer).__name__, flush=True)
t0 = time.time(); run = OnnxRunner("/y/yolo26l_384x640.onnx"); name = list(run.graph_inputs)[0]; print("load %.1fs input %s" % (time.time()-t0, name), flush=True)
jit = TinyJit(lambda x: next(iter(run({name: x}).values())).realize(), prune=True)
x = np.load("/y/input.npy"); ref = np.load("/y/ort_out.npy")
t0 = time.time()
for i in range(3): out = jit(Tensor(x).realize()).numpy()
print("warmup+compile 3 runs %.1fs" % (time.time()-t0), flush=True)
ts = []
for i in range(20):
  xt = Tensor(x).realize(); st = time.perf_counter(); o = jit(xt).numpy(); ts.append((time.perf_counter()-st)*1e3)
print("ms/frame median %.1f min %.1f (incl. readback)" % (np.median(ts), min(ts)))
print("vs onnxruntime: maxabs %.4g, box-rows maxabs %.4g, score-rows maxabs %.4g" % (np.abs(o-ref).max(), np.abs(o[0,:4]-ref[0,:4]).max(), np.abs(o[0,4:]-ref[0,4:]).max()))
p = o[0].T; sc = p[:, 4:].max(1); cl = p[:, 4:].argmax(1); k = np.where(sc > 0.25)[0]; k = k[np.argsort(-sc[k])]
b = np.c_[p[:, 0]-p[:, 2]/2, p[:, 1]-p[:, 3]/2 - 12, p[:, 0]+p[:, 2]/2, p[:, 1]+p[:, 3]/2 - 12]
keep = []
for i in k:
  if all(cl[i] != cl[j] or (lambda a, c: (max(0, min(a[2], c[2])-max(a[0], c[0]))*max(0, min(a[3], c[3])-max(a[1], c[1]))) / ((a[2]-a[0])*(a[3]-a[1])+(c[2]-c[0])*(c[3]-c[1])+1e-9) < 0.7)(b[i], b[j]) * 0 + (lambda a, c: (lambda inter: inter/((a[2]-a[0])*(a[3]-a[1])+(c[2]-c[0])*(c[3]-c[1])-inter+1e-9))(max(0, min(a[2], c[2])-max(a[0], c[0]))*max(0, min(a[3], c[3])-max(a[1], c[1]))))(b[i], b[j]) < 0.7 for j in keep): keep.append(i)
print("tinygrad boxes:", [[*map(lambda v: round(float(v), 1), b[i]), round(float(sc[i]), 3), int(cl[i])] for i in keep[:10]])
print("ultralytics  :", json.load(open("/y/ultra_ref.json")))
# fail when the boxes drift: same count and classes, boxes within 0.15 px (both lists are rounded to 0.1), scores within 0.01
got = sorted([[*map(lambda v: round(float(v), 1), b[i]), round(float(sc[i]), 3), int(cl[i])] for i in keep], key=lambda r: -r[4])
ref_b = sorted(json.load(open("/y/ultra_ref.json")), key=lambda r: -r[4])
ok = len(got) == len(ref_b) and all(g[5] == r[5] and abs(g[4]-r[4]) <= 0.01 and max(abs(g[j]-r[j]) for j in range(4)) <= 0.15 for g, r in zip(got, ref_b))
print("Y26", "OK" if ok else "FAIL", len(got), "boxes vs", len(ref_b))
if not ok: raise SystemExit(1)
