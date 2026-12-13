#!/bin/sh
# mu_cpu_vision_tts.sh: two more "what can a mothballed laptop still do" checks (Dan 12/09, E6410: "yolo26 potential node work",
# "tiny tts"), next to mu_cpu_ai_test.sh (speech-to-text + small LLMs). Docker (glibc) because the wheels do not run on musl.
#   VISION: YOLO26 through OpenVINO on the CPU (works down to SSE4.2, no AVX needed), static 640x640 input, OpenVINO IR from
#           <usb>/models/yolo26l_640_openvino_model (exported on the NUC from its own yolo26l.pt). Warm-up, then 5 timed
#           inferences on a synthetic frame: ms/frame, frames/s, and how long a 60 s clip at 1 frame/s would take. Every
#           yolo26*_openvino_model on the stick runs, nano first (Dan 12/10). Then Mirage (Cactus, 2-bit, 21 MB .cact from
#           <usb>/models/mirage or MU-USER/models/mirage) describes <usb>/models/bus.jpg; telemetry off (CACTUS_TELEMETRY=0).
#   TTS:    the same fixed sentence through each small voice: Piper (en_US lessac low), Kokoro-82M int8 (kokoro-onnx),
#           KittenTTS nano 0.8 int8 (15M): real-time factor = compute s / audio s, lower is faster (Dan 12/09 tiny-TTS list).
# Models stay on the stick (<usb>/models). Usage: doas sh mu_cpu_vision_tts.sh
set -u
HERE=$(cd "$(dirname "$0")" && pwd); M=${MU_MODELS:-$HERE/../models}; mkdir -p "$M"; M=$(cd "$M" && pwd)
H=$(hostname); R=$HERE/reports/$H.vision_tts.txt; mkdir -p "$HERE/reports"
echo "== $H $(date '+%F %T') threads=$(nproc) cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ *//')" | tee "$R"
# Tower LAN mirror first (Dan 12/12 "have tower pull and distribute"): http://192.168.1.2:8099 is a pull-through
# cache, so a miss is fetched once by Tower and then served to every node; the original site is the fallback.
# MU_MIRROR="<base> ..." tries those in order; MU_MIRROR="" goes straight to the internet.
# On the lab LAN (10.10.10.x) the ML350's copy (http://10.10.10.25:8090, filled from Tower) is tried first: it is on the
# switch, so bulk copies skip the USG (12/12: 66 MB/s vs 26 MB/s through the USG). Elsewhere it is left out.
if [ -z "${MU_MIRROR+x}" ]; then MU_MIRROR=http://192.168.1.2:8099
  ip addr 2>/dev/null | grep -q 'inet 10\.10\.10\.' && MU_MIRROR="http://10.10.10.25:8090 $MU_MIRROR"; fi
mirl() { case "$1" in https://huggingface.co/*) echo "hf/${1#https://huggingface.co/}" ;; https://github.com/*/releases/download/*) echo "gh/${1#https://github.com/}" ;; esac; }
wfetch() { _p=$(mirl "$1"); if [ -n "$_p" ]; then for _b in $MU_MIRROR; do wget -q -T 20 -O "$2" "$_b/$_p" && return 0; done; fi; wget -q -O "$2" "$1"; }
get() { [ -s "$M/$2" ] || { echo "download $2"; mkdir -p "$(dirname "$M/$2")"; wfetch "$1" "$M/$2.part" && mv "$M/$2.part" "$M/$2"; }; }
V=https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/low
get $V/en_US-lessac-low.onnx piper/en_US-lessac-low.onnx; get $V/en_US-lessac-low.onnx.json piper/en_US-lessac-low.onnx.json
K=https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0
get $K/kokoro-v1.0.int8.onnx kokoro/kokoro-v1.0.int8.onnx; get $K/voices-v1.0.bin kokoro/voices-v1.0.bin
cat > /tmp/mu_vt.py <<'PY'
import glob, json, os, time, wave, numpy as np
out = []
xs = sorted(glob.glob("/m/yolo26*_openvino_model/*.xml"), key=os.path.getsize)   # nano first, then large
if xs:
    import openvino as ov
    core = ov.Core()
    for x in xs:
        cm = core.compile_model(x, "CPU", {"PERFORMANCE_HINT": "LATENCY"})
        shp = list(cm.input(0).shape); img = np.random.default_rng(0).random(shp, dtype=np.float32)
        req = cm.create_infer_request(); req.infer({0: img})
        t = time.perf_counter(); n = 5
        for _ in range(n): req.infer({0: img})
        ms = (time.perf_counter() - t) / n * 1000
        out.append(f"VISION {os.path.basename(os.path.dirname(x))} on CPU (OpenVINO {ov.__version__.split('-')[0]}): {ms:.0f} ms/frame = {1000 / ms:.2f} fps; a 60 s clip at 1 frame/s takes {60 * ms / 1000:.0f} s")
else: out.append("VISION no OpenVINO YOLO model in /m")
mc = glob.glob("/m/mirage/mirage.cact") + glob.glob("/u/mirage/mirage.cact")
if mc and os.path.exists("/m/bus.jpg"):
    try:
        import cactus
        t = time.perf_counter(); mi = cactus.Mirage(weights=mc[0]); r = mi.describe("/m/bus.jpg"); first = time.perf_counter() - t
        t = time.perf_counter(); n = 3
        for _ in range(n): r = mi.describe("/m/bus.jpg")
        ms = (time.perf_counter() - t) / n * 1000
        out.append(f"VISION mirage (Cactus, 2-bit, 21 MB) bus.jpg: {ms:.0f} ms/image ({first:.1f} s first call incl. load)")
        out.append("MIRAGE " + json.dumps(r)[:600])
    except Exception as e: out.append(f"VISION mirage failed: {type(e).__name__}: {str(e)[:200]}")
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
    import os, sys
    if os.environ.get("KL"): sys.path.append(os.environ["KL"])	# MU-USER fallback: appended, so the image's numpy/onnxruntime win
    from kittentts import KittenTTS
    m = KittenTTS("KittenML/kitten-tts-nano-0.8-int8"); return m.generate(txt), 24000
tts("piper en_US-lessac-low (5M)", piper_run); tts("kokoro-82M int8", kokoro_run); tts("kitten-tts nano 0.8 int8 (15M)", kitten_run) if __import__("os").environ.get("KIT") else None
print("\n".join(out))
PY
U=/media/mu-user/models; [ -d $U ] || U=$M
# KittenTTS: its misaki[en] extra pulls torch and filled the E6410 (12/10), so the wheel and misaki go in with --no-deps plus the light deps (427 MB, tested 12/10); needs 1 GB free, MU_KITTEN=1 forces, 0 skips
F=$(df -Pk "$(docker info -f '{{.DockerRootDir}}' 2>/dev/null || echo /var/lib/docker)" 2>/dev/null | awk 'NR==2 {print int($4/1048576)}')
# Fallback when Docker's disk is short: install Kitten once into MU-USER/pylib (pip --target, 732 MB on the E6410, RTF 0.70, 12/10)
KW=https://github.com/KittenML/KittenTTS/releases/download/0.8.1/kittentts-0.8.1-py3-none-any.whl; KIT=; KL=
UF=$( [ -w /media/mu-user ] && df -Pk /media/mu-user | awk 'NR==2 {print int($4/1048576)}' )
if [ "${MU_KITTEN:-}" = 1 ] || { [ "${MU_KITTEN:-}" != 0 ] && [ "${F:-0}" -ge 1 ]; }; then KIT=$KW
elif [ "${MU_KITTEN:-}" != 0 ] && { [ -f /media/mu-user/pylib/kittentts/__init__.py ] || [ "${UF:-0}" -ge 1 ]; }; then KIT=$KW; KL=/media/mu-user/pylib; mkdir -p $KL; echo "TTS    kitten-tts: Docker disk ${F:-?} GB free, using MU-USER/pylib"
else echo "TTS    kitten-tts skipped: Docker disk ${F:-?} GB and MU-USER ${UF:-?} GB free, needs 1 (MU_KITTEN=1 forces it)"; fi
docker run --rm -e KIT="$KIT" -e KL="${KL:+/pl}" ${KL:+-v $KL:/pl} -e HF_HOME=/m/hf -e CACTUS_TELEMETRY=0 -e DO_NOT_TRACK=1 -e HF_HUB_DISABLE_TELEMETRY=1 -v "$M":/m -v "$U":/u:ro -v /tmp/mu_vt.py:/t.py:ro python:3.12-slim sh -c "for p in numpy openvino cactus-compute piper-tts kokoro-onnx; do pip -q install --root-user-action=ignore --no-cache-dir \$p > /tmp/pip.log 2>&1 || echo \"PIP failed: \${p##*/} (\$(grep -m1 -iE \"error\" /tmp/pip.log | cut -c1-120))\"; done; [ -z \"\$KIT\" ] || [ -f /pl/kittentts/__init__.py ] || { T=\${KL:+--target \$KL}; pip -q install --root-user-action=ignore --no-cache-dir \$T --no-deps \$KIT misaki > /tmp/pip.log 2>&1 && pip -q install --root-user-action=ignore --no-cache-dir \$T addict regex num2words spacy espeakng_loader phonemizer-fork soundfile huggingface_hub >> /tmp/pip.log 2>&1 || echo \"PIP failed: kitten (\$(grep -m1 -iE error /tmp/pip.log | cut -c1-120))\"; }; python /t.py" 2>&1 | tee -a "$R"
echo "report: $R"
