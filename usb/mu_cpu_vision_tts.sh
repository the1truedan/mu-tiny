#!/bin/sh
# mu_cpu_vision_tts.sh: two more "what can a mothballed laptop still do" checks (Dan 12/09, E6410: "yolo26 potential node work",
# "tiny tts"), next to mu_cpu_ai_test.sh (speech-to-text + small LLMs). Docker (glibc) because the wheels do not run on musl.
#   VISION: YOLO26 through OpenVINO on the CPU (works down to SSE4.2, no AVX needed), static 640x640 input, OpenVINO IR from
#           <usb>/models/yolo26l_640_openvino_model (exported on the NUC from its own yolo26l.pt). Warm-up, then 5 timed
#           inferences on a synthetic frame: ms/frame, frames/s, and how long a 60 s clip at 1 frame/s would take.
#   TTS:    Piper (en_US lessac low voice, public model) speaks a fixed sentence: real-time factor = compute s / audio s.
# Models stay on the stick (<usb>/models). Usage: doas sh mu_cpu_vision_tts.sh
set -u
HERE=$(cd "$(dirname "$0")" && pwd); M=${MU_MODELS:-$HERE/../models}; mkdir -p "$M"; M=$(cd "$M" && pwd)
H=$(hostname); R=$HERE/reports/$H.vision_tts.txt; mkdir -p "$HERE/reports"
echo "== $H $(date '+%F %T') threads=$(nproc) cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ *//')" | tee "$R"
get() { [ -s "$M/$2" ] || { echo "download $2"; mkdir -p "$(dirname "$M/$2")"; wget -q -O "$M/$2.part" "$1" && mv "$M/$2.part" "$M/$2"; }; }
V=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/low
get $V/en_US-lessac-low.onnx piper/en_US-lessac-low.onnx; get $V/en_US-lessac-low.onnx.json piper/en_US-lessac-low.onnx.json
cat > /tmp/mu_vt.py <<'PY'
import glob, json, os, time, wave, numpy as np
out = []
x = glob.glob("/m/yolo26*_openvino_model/*.xml")
if x:
    import openvino as ov
    core = ov.Core(); cm = core.compile_model(x[0], "CPU", {"PERFORMANCE_HINT": "LATENCY"})
    shp = list(cm.input(0).shape); img = np.random.default_rng(0).random(shp, dtype=np.float32)
    req = cm.create_infer_request(); req.infer({0: img})
    t = time.perf_counter(); n = 5
    for _ in range(n): req.infer({0: img})
    ms = (time.perf_counter() - t) / n * 1000
    out.append(f"VISION {os.path.basename(os.path.dirname(x[0]))} input {shp} on CPU (OpenVINO {ov.__version__}): {ms:.0f} ms/frame = {1000 / ms:.2f} fps; a 60 s clip at 1 frame/s takes {60 * ms / 1000:.0f} s")
else: out.append("VISION no OpenVINO YOLO model in /m")
try:
    from piper import PiperVoice
    v = PiperVoice.load("/m/piper/en_US-lessac-low.onnx"); txt = "Good morning. This is a test of a small voice running on an old laptop."
    t = time.perf_counter()
    with wave.open("/tmp/tts.wav", "wb") as w: v.synthesize_wav(txt, w)
    c = time.perf_counter() - t
    with wave.open("/tmp/tts.wav") as w: a = w.getnframes() / w.getframerate()
    out.append(f"TTS    piper en_US-lessac-low: {a:.1f} s of speech in {c:.1f} s, RTF {c / a:.2f} ({'faster' if c < a else 'slower'} than real time)")
except Exception as e: out.append(f"TTS    failed: {type(e).__name__}: {str(e)[:150]}")
print("\n".join(out))
PY
docker run --rm -v "$M":/m -v /tmp/mu_vt.py:/t.py:ro python:3.12-slim sh -c "pip -q install --no-cache-dir openvino piper-tts numpy 2>&1 | grep -v -e notice -e WARNING | tail -2; python /t.py" 2>&1 | tee -a "$R"
echo "report: $R"
