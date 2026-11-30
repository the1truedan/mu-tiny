import shutil, json, numpy as np, cv2, ultralytics, os
from ultralytics import YOLO
from ultralytics.utils import ASSETS
o = "/out"; img = cv2.resize(cv2.imread(str(ASSETS / "zidane.jpg")), (640, 360)); cv2.imwrite(f"{o}/frame640x360.jpg", img)
shutil.copy("/m/yolo26l.pt", "/tmp/yolo26l.pt")
m = YOLO("/tmp/yolo26l.pt")
r = m.predict(img, imgsz=(384, 640), conf=0.25, verbose=False)[0]
ref = [[*map(lambda v: round(float(v), 1), b.xyxy[0]), round(float(b.conf), 3), int(b.cls)] for b in r.boxes]
print("ultralytics", ultralytics.__version__, "boxes (x1,y1,x2,y2,conf,cls):", ref)
p = m.export(format="onnx", imgsz=(384, 640), opset=17, simplify=True, dynamic=False)
shutil.copy(p, f"{o}/yolo26l_384x640.onnx")
# identical letterboxed input: 640x360 -> pad 12 top/bottom -> 640x384, RGB, /255, NCHW
lb = cv2.copyMakeBorder(img, 12, 12, 0, 0, cv2.BORDER_CONSTANT, value=(114, 114, 114))
x = (lb[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32) / 255.0).copy(); np.save(f"{o}/input.npy", x)
import onnxruntime as ort
s = ort.InferenceSession(f"{o}/yolo26l_384x640.onnx"); y = s.run(None, {s.get_inputs()[0].name: x})[0]; np.save(f"{o}/ort_out.npy", y)
print("onnx out shape", y.shape, "ort top:", [[round(float(v), 1) for v in row[:4]] + [round(float(row[4]), 3), int(row[5])] for row in y[0] if row[4] > 0.25])
json.dump(ref, open(f"{o}/ultra_ref.json", "w"))
