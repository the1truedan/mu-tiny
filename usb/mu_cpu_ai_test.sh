#!/bin/sh
# mu_cpu_ai_test.sh: can a mothballed laptop CPU run speech-to-text and a small decision LLM? (Dan 11/30)
# Runs in Docker (glibc images) because the prebuilt wheels and binaries do not run on Alpine's musl.
#   ASR: Parakeet-TDT-0.6B-v3 int8 (sherpa-onnx export of nvidia/parakeet-tdt-0.6b-v3) on the model's own test WAVs
#        (public sample audio shipped in the tarball, nothing of ours). Prints RTF = compute s / audio s.
#   LLM: Qwen3 0.6B/1.7B and Qwen3.5 0.8B/2B Q4_K_M on llama.cpp's CPU server: prompt and generation tokens/s, plus three yes/no
#        decision prompts with known answers (no thinking, temperature 0).
# Models are kept on the stick (<usb>/models) so a re-run skips the download. Usage: doas sh mu_cpu_ai_test.sh
set -u
HERE=$(cd "$(dirname "$0")" && pwd); M=${MU_MODELS:-$HERE/../models}; mkdir -p "$M"; M=$(cd "$M" && pwd)
T=$(nproc); echo "== $(hostname) $(date '+%F %T') threads=$T governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null)"
# Tower LAN mirror first (Dan 12/12 "have tower pull and distribute"): http://192.168.1.2:8099 is a pull-through
# cache, so a miss is fetched once by Tower and then served to every node; the original site is the fallback.
# MU_MIRROR="<base> ..." tries those in order; MU_MIRROR="" goes straight to the internet.
# On the lab LAN (10.10.10.x) the ML350's copy (http://10.10.10.25:8090, filled from Tower) is tried first: it is on the
# switch, so bulk copies skip the USG (12/12: 66 MB/s vs 26 MB/s through the USG). Elsewhere it is left out.
if [ -z "${MU_MIRROR+x}" ]; then MU_MIRROR=http://192.168.1.2:8099
  ip addr 2>/dev/null | grep -q 'inet 10\.10\.10\.' && MU_MIRROR="http://10.10.10.25:8090 $MU_MIRROR"; fi
mirl() { case "$1" in https://huggingface.co/*) echo "hf/${1#https://huggingface.co/}" ;; https://github.com/*/releases/download/*) echo "gh/${1#https://github.com/}" ;; esac; }
wfetch() { _p=$(mirl "$1"); if [ -n "$_p" ]; then for _b in $MU_MIRROR; do wget -q -T 20 -O "$2" "$_b/$_p" && return 0; done; fi; wget -q -O "$2" "$1"; }
get() { [ -s "$M/$2" ] || { echo "download $2"; wfetch "$1" "$M/$2.part" && mv "$M/$2.part" "$M/$2" || { rm -f "$M/$2.part"; echo "download $2 failed (free: $(df -h "$M" | awk 'NR==2{print $4}'))"; }; }; }
LL=${MU_LLMS:-qwen3-0.6b-q4_k_m.gguf qwen3-1.7b-q4_k_m.gguf qwen3.5-0.8b-q4_k_m.gguf qwen3.5-2b-q4_k_m.gguf}
want() { case " $LL " in *" $1 "*) return 0;; esac; return 1; }	# only fetch what this run tests (llm2 re-fetched 3.3 GB of Qwen into MU-USER and filled it, Dan 12/10)

# --- ASR
P=sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8
if [ "${MU_SKIP_ASR:-0}" = 1 ]; then echo "ASR skipped (MU_SKIP_ASR=1)"
elif [ ! -d "$M/$P" ]; then
	get "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/$P.tar.bz2" "$P.tar.bz2" &&
	tar -xjf "$M/$P.tar.bz2" -C "$M" && rm -f "$M/$P.tar.bz2"
fi
cat > "$M/asr.py" <<'EOF'
import sys, time, wave, glob, os, numpy as np, sherpa_onnx
d = sys.argv[1]; t = int(sys.argv[2])
t0 = time.time()
r = sherpa_onnx.OfflineRecognizer.from_transducer(encoder=f"{d}/encoder.int8.onnx", decoder=f"{d}/decoder.int8.onnx",
    joiner=f"{d}/joiner.int8.onnx", tokens=f"{d}/tokens.txt", model_type="nemo_transducer", num_threads=t)
print(f"ASR load {time.time()-t0:.1f} s")
ta = tc = 0.0
for f in sorted(glob.glob(f"{d}/test_wavs/*.wav")):
    w = wave.open(f); sr = w.getframerate(); x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32) / 32768
    s = r.create_stream(); s.accept_waveform(sr, x); t1 = time.time(); r.decode_stream(s); dt = time.time() - t1
    dur = len(x) / sr; ta += dur; tc += dt
    print(f"ASR {os.path.basename(f)} {dur:.1f}s audio in {dt:.2f}s (RTF {dt/dur:.3f}): {s.result.text[:90]}")
print(f"ASR TOTAL {ta:.1f}s audio in {tc:.2f}s, RTF {tc/ta:.3f} ({ta/tc:.1f}x real time), {t} threads")
EOF
[ "${MU_SKIP_ASR:-0}" = 1 ] || docker run --rm -v "$M:/m" python:3.12-slim sh -c "pip install -q --root-user-action=ignore sherpa-onnx numpy 2>&1 | tail -1; python /m/asr.py /m/$P $T" 2>&1 | grep -E "^ASR|rror"

# --- LLM
want qwen3-0.6b-q4_k_m.gguf && get https://huggingface.co/unsloth/Qwen3-0.6B-GGUF/resolve/main/Qwen3-0.6B-Q4_K_M.gguf qwen3-0.6b-q4_k_m.gguf
want qwen3-1.7b-q4_k_m.gguf && get https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf qwen3-1.7b-q4_k_m.gguf
# Qwen3.5 small series (Feb 2026; thinking off by default), checked against Hugging Face's SHA-256 (Dan 12/09)
getv() { get "$1" "$2"; [ -s "$M/$2" ] && { echo "$3  $M/$2" | sha256sum -c -s || { echo "LLM $2 SHA-256 mismatch, removed"; rm -f "$M/$2"; }; }; }
want qwen3.5-0.8b-q4_k_m.gguf && getv https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF/resolve/main/Qwen3.5-0.8B-Q4_K_M.gguf qwen3.5-0.8b-q4_k_m.gguf bd258782e35f7f458f8aced1adc053e6e92e89bc735ba3be89d38a06121dc517
want qwen3.5-2b-q4_k_m.gguf && getv https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/main/Qwen3.5-2B-Q4_K_M.gguf qwen3.5-2b-q4_k_m.gguf aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223
# CPU picks from the 2026 small-model roundups (Dan 12/09): only fetched when named in MU_LLMS (they add 1.5 GB)
case " ${MU_LLMS:-} " in *llama-3.2-1b*) getv https://huggingface.co/unsloth/Llama-3.2-1B-Instruct-GGUF/resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf llama-3.2-1b-q4_k_m.gguf 3f5a22426976ab26cfe84dba63c1d08391717abb1af893e10f1b2968d862dcc1 ;; esac
case " ${MU_LLMS:-} " in *lfm2.5-1.2b*) getv https://huggingface.co/LiquidAI/LFM2.5-1.2B-Instruct-GGUF/resolve/main/LFM2.5-1.2B-Instruct-Q4_K_M.gguf lfm2.5-1.2b-q4_k_m.gguf b1b3de114215d9507409a662a501a631095a479a419584e8a2ded6304b19b4f5 ;; esac
case " ${MU_LLMS:-} " in *smollm2-1.7b*) getv https://huggingface.co/HuggingFaceTB/SmolLM2-1.7B-Instruct-GGUF/resolve/main/smollm2-1.7b-instruct-q4_k_m.gguf smollm2-1.7b-q4_k_m.gguf decd2598bc2c8ed08c19adc3c8fdd461ee19ed5708679d1c54ef54a5a30d4f33 ;; esac
case " ${MU_LLMS:-} " in *gemma-3-1b*) getv https://huggingface.co/unsloth/gemma-3-1b-it-GGUF/resolve/main/gemma-3-1b-it-Q4_K_M.gguf gemma-3-1b-q4_k_m.gguf 8270790f3ab69fdfe860b7b64008d9a19986d8df7e407bb018184caa08798ebd ;; esac
case " ${MU_LLMS:-} " in *granite-4.0-1b*) getv https://huggingface.co/ibm-granite/granite-4.0-1b-GGUF/resolve/main/granite-4.0-1b-Q4_K_M.gguf granite-4.0-1b-q4_k_m.gguf 22ec0f9cc99a90185312de3c882c84e7bd6789bdd050389844380a01a831d7f1 ;; esac
# llm-big (Dan 12/12, the NUC's 32 GB): only fetched when named in MU_LLMS (5.0 + 9.0 + 18.6 GB). sha256 = HF LFS oid.
case " ${MU_LLMS:-} " in *qwen3-8b-q4*) getv https://huggingface.co/unsloth/Qwen3-8B-GGUF/resolve/main/Qwen3-8B-Q4_K_M.gguf qwen3-8b-q4_k_m.gguf 120307ba529eb2439d6c430d94104dabd578497bc7bfe7e322b5d9933b449bd4;; esac
case " ${MU_LLMS:-} " in *qwen3-14b-q4*) getv https://huggingface.co/unsloth/Qwen3-14B-GGUF/resolve/main/Qwen3-14B-Q4_K_M.gguf qwen3-14b-q4_k_m.gguf 5eaa0870bd81ed3b58a630a271234cfa604e43ffb3a19cd68e54a80dd9d52a66;; esac
case " ${MU_LLMS:-} " in *qwen3-30b-a3b*) getv https://huggingface.co/unsloth/Qwen3-30B-A3B-Instruct-2507-GGUF/resolve/main/Qwen3-30B-A3B-Instruct-2507-Q4_K_M.gguf qwen3-30b-a3b-2507-q4_k_m.gguf 6c997b8af17debdfb01d890214400ccbab00db6acc0ba8da5de1cc906c4774d0;; esac
for g in $LL; do
	[ -s "$M/$g" ] || { echo "LLM $g missing"; continue; }
	need=$(( $(wc -c < "$M/$g") / 1048576 + 1536 )); have=$(free -m | awk 'NR==2{print $7}')	# model + ~1.5 GB for KV cache/runtime
	[ "$have" -ge "$need" ] || { echo "LLM $g skipped: needs ~${need} MB free RAM, have ${have} MB"; continue; }
	docker rm -f mu-llm >/dev/null 2>&1
	docker run -d --name mu-llm -p 127.0.0.1:8099:8080 -v "$M:/m" ghcr.io/ggml-org/llama.cpp:server \
		-m "/m/$g" -t "$T" -c 2048 --host 0.0.0.0 --port 8080 >/dev/null || { echo "LLM server failed"; continue; }
	for i in $(seq ${MU_LLM_WAIT:-60}); do wget -q -O- 127.0.0.1:8099/health 2>/dev/null | grep -q ok && break; sleep 2; done
	ok=0
	for q in "Is 17 a prime number?|yes" "Is a mile shorter than a kilometer?|no" "If the stove is on and nobody is home, should someone be called?|yes"; do
		want=${q#*|}; ask=${q%|*}
		body=$(printf '{"messages":[{"role":"user","content":"%s Answer with one word, yes or no. /no_think"}],"temperature":0,"max_tokens":24,"chat_template_kwargs":{"enable_thinking":false}}' "$ask")
		out=$(wget -q -O- --header 'Content-Type: application/json' --post-data "$body" 127.0.0.1:8099/v1/chat/completions)
		a=$(echo "$out" | sed -nE 's/.*"content":"([^"]*)".*/\1/p' | sed 's/<think>.*<\/think>//; s/\\n//g' | tr 'A-Z' 'a-z' | grep -oE 'yes|no' | head -1)
		[ "$a" = "$want" ] && ok=$((ok+1))
		echo "LLM $g Q: $ask -> ${a:-?} (want $want)"
	done
	body='{"prompt":"Write a short note to a caregiver about checking the front door lock each night.","n_predict":128,"temperature":0,"ignore_eos":true}'
	# ignore_eos: always write all 128 tokens, so every model is timed on the same work. SmolLM2 1.7B ends its raw (no chat
	# template) answer on its first token, which logged "generate 0.0 tok/s" on every node since 12/10 (Dan 12/12).
	out=$(wget -q -O- --header 'Content-Type: application/json' --post-data "$body" 127.0.0.1:8099/completion)
	pp=$(echo "$out" | sed -nE 's/.*"prompt_per_second":([0-9.]+).*/\1/p'); tg=$(echo "$out" | sed -nE 's/.*"predicted_per_second":([0-9.]+).*/\1/p')
	[ -n "$tg" ] || echo "LLM $g speed run gave no answer (server died? free RAM $(free -m | awk 'NR==2{print $7}') MB)"
	echo "LLM TOTAL $g decisions $ok/3, prompt ${pp%.*} tok/s, generate $(printf '%.1f' "${tg:-0}") tok/s, $T threads"
	docker rm -f mu-llm >/dev/null 2>&1
done
echo "== done $(date '+%F %T')"
