#!/bin/sh
# mu_cpu_vision_tts.sh: two more "what can a mothballed laptop still do" checks (Dan 12/09, E6410: "yolo26 potential node work",
# "tiny tts"), next to mu_cpu_ai_test.sh (speech-to-text + small LLMs). Docker (glibc) because the wheels do not run on musl.
#   VISION: YOLO26 through OpenVINO on the CPU (works down to SSE4.2, no AVX needed), static 640x640 input, OpenVINO IR from
#           <usb>/models/yolo26l_640_openvino_model (exported on the NUC from its own yolo26l.pt). Warm-up, then 5 timed
#           inferences on a synthetic frame: ms/frame, frames/s, and how long a 60 s clip at 1 frame/s would take.
#   TTS:    the same fixed sentence through each small voice: Piper (en_US lessac low), Kokoro-82M int8 (kokoro-onnx),
#           KittenTTS nano 0.8 int8 (15M): real-time factor = compute s / audio s, lower is faster (Dan 12/09 tiny-TTS list).
# Models stay on the stick (<usb>/models). Usage: doas sh mu_cpu_vision_tts.sh
set -u
HERE=$(cd "$(dirname "$0")" && pwd); M=${MU_MODELS:-$HERE/../models}; mkdir -p "$M"; M=$(cd "$M" && pwd)
H=$(hostname); R=$HERE/reports/$H.vision_tts.txt; mkdir -p "$HERE/reports"
echo "== $H $(date '+%F %T') threads=$(nproc) cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ *//')" | tee "$R"
get() { [ -s "$M/$2" ] || { echo "download $2"; mkdir -p "$(dirname "$M/$2")"; wget -q -O "$M/$2.part" "$1" && mv "$M/$2.part" "$M/$2"; }; }
V=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/low
get $V/en_US-lessac-low.onnx piper/en_US-lessac-low.onnx; get $V/en_US-lessac-low.onnx.json piper/en_US-lessac-low.onnx.json
K=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
get $K/kokoro-v1.0.int8.onnx kokoro/kokoro-v1.0.int8.onnx; get $K/voices-v1.0.bin kokoro/voices-v1.0.bin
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
txt = "Good morning. This is a test of a small voice running on an old laptop."
def tts(name, fn):
    try:
        t = time.perf_counter(); audio, sr = fn(); c = time.perf_counter() - t; a = len(audio) / sr
        out.append(f"TTS    {name}: {a:.1f} s of speech in {c:.1f} s, RTF {c / a:.2f} ({'faster' if c < a else 'slower'} than real time)")
    except Exception as e: out.append(f"TTS    {name} failed: {type(e).__name__}: {str(e)[:150]}")
def piper_run():
    from piper import PiperVoice
    v = PiperVoice.load("/m/piper/en_US-lessac-low.onnx")
    with wave.open("/tmp/tts.wav", "wb") as w: v.synthesize_wav(txt, w)
    with wave.open("/tmp/tts.wav") as w: return np.zeros(w.getnframes()), w.getframerate()
def kokoro_run():
    from kokoro_onnx import Kokoro
    k = Kokoro("/m/kokoro/kokoro-v1.0.int8.onnx", "/m/kokoro/voices-v1.0.bin"); return k.create(txt, voice="af_heart", speed=1.0, lang="en-us")
def kitten_run():
    from kittentts import KittenTTS
    m = KittenTTS("KittenML/kitten-tts-nano-0.8-int8"); return m.generate(txt), 24000
tts("piper en_US-lessac-low (5M)", piper_run); tts("kokoro-82M int8", kokoro_run); tts("kitten-tts nano 0.8 int8 (15M)", kitten_run)
print("\n".join(out))
PY
docker run --rm -e HF_HOME=/m/hf -v "$M":/m -v /tmp/mu_vt.py:/t.py:ro python:3.12-slim sh -c "pip -q install --no-cache-dir openvino piper-tts kokoro-onnx https://github.com/KittenML/KittenTTS/releases/download/0.8.1/kittentts-0.8.1-py3-none-any.whl numpy 2>&1 | grep -v -e notice -e WARNING | tail -2; python /t.py" 2>&1 | tee -a "$R"
echo "report: $R"
