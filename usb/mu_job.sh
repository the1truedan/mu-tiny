#!/bin/sh
# mu_job.sh: run a compute or test job on this µ node and keep its log on the stick (Dan 12/06: "compute instructions and
# job logs"). Logs go to MU-USER/jobs (the exFAT part: readable on Windows, macOS, Linux), else MUDATA mu/jobs.
# One file per run, <when>_<host>_<job>.log, and one line per run in jobs/index.tsv (start, end, host, job, rc, seconds, log).
#   sh mu_job.sh numpy             numpy fp32 matmul GFLOPS (1024, 2048) + a solve check
#   sh mu_job.sh smoke             mu_smoke.sh: network, ssh, doas, docker, clock ... PASS/FAIL
#   sh mu_job.sh pwned             mu_pwned.sh: CPU, RAM, disks, every GPU + OpenCL/Vulkan compute; the machine report
#   sh mu_job.sh disk              this stick: sequential read and write MB/s (write = a 128 MB temp file, removed)
#   sh mu_job.sh bench             dek_bench.sh: game FPS, FSR off / FSR 1 / FSR 3.1 (stops the menu, starts it again)
#   sh mu_job.sh ai                mu_cpu_ai_test.sh: speech-to-text + small LLM on the CPU (Docker; models kept on the stick)
#   sh mu_job.sh igpu              ext/igpu: GLES2 GPU math vs numpy, fill, texture, video decode CPU vs VA-API
#   sh mu_job.sh vision            mu_cpu_vision_tts.sh: YOLO26 on OpenVINO + Piper / Kokoro / Kitten text-to-speech
#   sh mu_job.sh video             mu_video_test.sh: transcode speeds a Tdarr node would run (HEVC, 720p H.264, AV1, VA-API)
#   sh mu_job.sh llm2              the extra small LLMs (Llama 3.2 1B, LFM2.5 1.2B, SmolLM2 1.7B, Gemma 3 1B, Granite 4.0 1B), models on MU-USER
#   sh mu_job.sh julia             mu_julia_test.sh: Julia-1 ("drunk Julia", 144M decision model) time to a decision, 1/2/all threads
#   sh mu_job.sh glcompute         ext/gles2: matmul on the GPU through GLES2/3 (no Vulkan/OpenCL needed), GFLOPS checked vs numpy
#   sh mu_job.sh llmvk             mu_llmvk.sh: llama.cpp on each Vulkan GPU vs the CPU (Qwen3 0.6B), reports/<host>.llmvk.txt (Dan 12/11)
#   sh mu_job.sh cuda [BEAM=2]     mu_cuda.sh tg: tinygrad matmul on the NVIDIA CUDA profile (pulled, not bundled; needs mu_cuda.sh load) (Dan 12/12)
#   sh mu_job.sh caps              mu_caps.py: compute report for M.A.N.A.G.E.R. (chipset, video engine, Vulkan, measured speeds -> tools)
#   sh mu_job.sh gamut             all of the above, in that order (Dan 12/06 "full gamut test"; 12/10 "full sweep")
#   sh mu_job.sh spoilers          heavy titles hands-free off Tower's share: Dreamcast, DOS DOOM, C64, Crysis, GTA III
#   sh mu_job.sh run -- CMD ...    any command
#   sh mu_job.sh list              the last 15 runs
# From the orchestrator: tools/mu_fleet.sh numpy (every node at once; each node also keeps its own log here).
set -u
[ "$(id -u)" = 0 ] || exec doas env MU_MODELS="${MU_MODELS:-}" sh "$0" "$@"	# doas clears the env; carry MU_MODELS (Dan 12/12: llm2 on the E6410 MUSTORE)
K=$(cd "$(dirname "$0")" && pwd); J=${1:-list}; shift || true; [ "${1:-}" = -- ] && shift
jobdir() {
	for d in /media/mu-user /media/mudata/mu "$K"; do
		mountpoint -q /media/mu-user || [ "$d" != /media/mu-user ] || continue
		mkdir -p "$d/jobs" 2>/dev/null && touch "$d/jobs/.w" 2>/dev/null && rm -f "$d/jobs/.w" && { echo "$d/jobs"; return; }
	done; mkdir -p /tmp/jobs; echo /tmp/jobs; }
D=$(jobdir); I=$D/index.tsv; H=$(hostname)
[ -s "$I" ] || printf 'start\tend\thost\tjob\trc\tseconds\tlog\n' > "$I"
if [ "$J" = list ]; then echo "job logs: $D"; tail -n +2 "$I" | tail -15 | awk -F'\t' '{printf "%-19s  %-6s rc=%-3s %5ss  %s\n", $1, $4, $5, $6, $3}'; exit 0; fi

numpy() { python3 -I -c '
import numpy as np, time, os
np.random.seed(0); r=[]
for n in (1024, 2048):
    a=np.random.rand(n,n).astype(np.float32); b=np.random.rand(n,n).astype(np.float32); a@b
    t=time.perf_counter(); k=3
    for _ in range(k): c=a@b
    dt=(time.perf_counter()-t)/k; r.append("%d:%.1f" % (n, 2*n**3/dt/1e9))
x=np.random.rand(512,512); ok=np.allclose(np.linalg.solve(x, x@np.ones(512)), 1, atol=1e-6)
print("numpy", np.__version__, "cores", os.cpu_count(), "GFLOPS", " ".join(r), "solve", "OK" if ok else "FAIL")'; }
disk() {	# the stick this node booted from: MUDATA's disk
	p=$(awk '$2=="/media/mudata"{print $1; exit}' /proc/mounts); [ -b "${p:-/x}" ] || p=$(findfs LABEL=MUDATA 2>/dev/null)	# mounted first (Acer 12/06: findfs named the SSD); [ -b "${p:-/x}" ] || { echo "no MUDATA"; return 1; }
	b=$(basename "$(readlink -f /sys/class/block/${p#/dev/}/..)"); sb=/sys/block/$b
	u=$(readlink -f $sb/device | grep -o 'usb[0-9]*/[0-9-]*' | head -1); sp=$(cat /sys/bus/usb/devices/${u##*/}/speed 2>/dev/null)
	echo "stick /dev/$b $(( $(cat $sb/size) / 2048 )) MB, model $(cat $sb/device/model 2>/dev/null | tr -s ' '), link ${sp:-?} Mb/s"
	cs() { awk '{printf "%d", $1 * 100}' /proc/uptime; }	# centiseconds (busybox date has no %N)
	t0=$(cs); dd if=/dev/$b of=/dev/null bs=4M count=64 skip=16 iflag=direct 2>/dev/null; t1=$(cs)
	echo "read  256 MB: $(( 25600 / (t1 - t0 + 1) )) MB/s"
	f=$D/.mu_speed; t0=$(cs); dd if=/dev/zero of="$f" bs=4M count=32 conv=fsync 2>/dev/null; t1=$(cs); rm -f "$f"
	echo "write 128 MB ($D): $(( 12800 / (t1 - t0 + 1) )) MB/s"
	df -h /media/mudata /media/mu-user 2>/dev/null | sed 1d; }
step() {	# step NAME CMD...: one job, its own log + index line
	n=$1; shift; L=$D/$(date +%Y%m%d_%H%M%S)_${H}_$n.log; s=$(date +%s); w=$(date '+%F %T')
	# mu_watch: status ping every 60 s into the log, stops a job with no output and no CPU for MU_STALL (900 s; 60 s once
	# the kernel logs a GPU hang) or past MU_HARD (7200 s); rc 125 = stall, 124 = hard timeout (Dan 12/10)
	{ echo "== $n on $H, $(date '+%F %T'), kernel $(uname -r)"; sh "$K/mu_watch.sh" -n "$n" -- "$@"; } > "$L" 2>&1 < /dev/null; rc=$?
	# mu_tidy: stopped containers + idle images out after every job, so the next job has room to pull its own (Dan 12/10)
	[ "${MU_TIDY:-1}" = 1 ] && [ -f "$K/mu_tidy.sh" ] && sh "$K/mu_tidy.sh" >> "$L" 2>&1
	e=$(date +%s); printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$w" "$(date '+%F %T')" "$H" "$n" $rc $((e - s)) "${L##*/}" >> "$I"
	echo "$n rc=$rc $((e - s))s  $(grep -aE 'WATCH.(STALL|TIMEOUT)|MU_SMOKE|PWNED|GFLOPS|MB/s|RTF|tok/s|PLAY\|IGPU|^JULIA|DECODE|VISION|^TTS|^VIDEO|^== |^[A-Za-z0-9_ -]+ (speed|qc) (off|fsr1|fsr3) ' "$L" | tail -6 | tr '\n' ';' | cut -c1-400)"
	sync; return $rc; }
case $J in
numpy) step numpy sh "$K/mu_job.sh" _numpy ;;   # functions run via a fresh sh: mu_watch execs its command in a child, where a bare function name is rc 127 (Dan 12/11)
_numpy) numpy ;;
_disk) disk ;;
smoke) step smoke sh "$K/mu_smoke.sh" ;;
pwned) step pwned sh -c "sh '$K/mu_pwned.sh'; cat '$K/reports/$H.txt'" ;;
disk)  step disk sh "$K/mu_job.sh" _disk ;;
bench) step bench sh "$K/dek_bench.sh" ;;
ai)    step ai timeout 2400 sh "$K/mu_cpu_ai_test.sh" ;;
igpu)  step igpu sh "$K/ext/igpu/run.sh" ;;
vision) step vision timeout 2400 sh "$K/mu_cpu_vision_tts.sh" ;;
video) step video timeout 3600 sh "$K/mu_video_test.sh" ;;
llm2)  step llm2 env MU_SKIP_ASR=1 MU_LLMS="llama-3.2-1b-q4_k_m.gguf lfm2.5-1.2b-q4_k_m.gguf smollm2-1.7b-q4_k_m.gguf gemma-3-1b-q4_k_m.gguf granite-4.0-1b-q4_k_m.gguf" MU_MODELS="${MU_MODELS:-$(if [ -w /media/mu-user ]; then echo /media/mu-user/models; else echo "$K/../models"; fi)}" timeout 2400 sh "$K/mu_cpu_ai_test.sh" ;;
llmbig|llm-big) step llmbig env MU_SKIP_ASR=1 MU_LLM_WAIT=450 MU_LLMS="qwen3-8b-q4_k_m.gguf qwen3-14b-q4_k_m.gguf qwen3-30b-a3b-2507-q4_k_m.gguf" MU_MODELS="${MU_MODELS:-$(if [ -w /media/mustore/models ]; then echo /media/mustore/models; elif [ -w /media/mu-user ]; then echo /media/mu-user/models; else echo "$K/../models"; fi)}" timeout 7200 sh "$K/mu_cpu_ai_test.sh" ;;	# Dan 12/12: NUC 32 GB; ~33 GB of models, 15 min load wait for USB sticks; not in gamut
julia) step julia sh "$K/mu_julia_test.sh" ;;
nano)  step nano sh "$K/mu_nano_test.sh" ;;	# Julia-2-Nano, same 16 asks as julia (Dan 12/12)
glcompute) step glcompute sh "$K/ext/gles2/run.sh" ;;
llmvk) step llmvk timeout 3000 sh "$K/mu_llmvk.sh" ;;
cuda)  step cuda timeout 3000 sh "$K/mu_cuda.sh" tg ${2:-} ;;
caps)  step caps python3 -I "$K/mu_caps.py" ;;
spoilers) step spoilers sh "$K/mu_spoilers.sh" ;;
gamut) echo "gamut on $H, logs in $D"; HOLD=$(sh "$K/mu_hold.sh" hold $$); n=0;   # menu off for the whole sweep: the cube frame is the only picture (12/10)
	 for x in smoke pwned disk numpy igpu glcompute bench ai llm2 julia vision video llmvk caps; do n=$((n+1))
		python3 "$K/mu_busy.py" "TESTS RUNNING: $x ($n OF 14)" 2>/dev/null	# one frame, black + the cube (Dan 12/10), no CPU after
		sh "$0" $x; done
	python3 "$K/mu_busy.py" "ALL TESTS DONE. LOGS IN MU-USER/JOBS" 2>/dev/null; [ "$HOLD" = held ] && sh "$K/mu_hold.sh" release $$; echo GAMUT_END ;;
run)   [ $# -gt 0 ] || { echo "run needs a command"; exit 1; }; step run "$@" ;;
*)     sed -n 2,16p "$0"; exit 1 ;;
esac
