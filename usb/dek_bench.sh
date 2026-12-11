#!/bin/sh
# dek_bench.sh [list] : speed run + FPS QC of the DEK titles on this node, FSR off / FSR 1 / FSR 3.1, all to OUT (960x720).
# speed = no frame cap, same FRAMES every row (Doom: the built-in demos, like doombench.sh). qc = paced at the title's own rate.
# One TSV row per run -> <kit>/reports/dek_bench_<host>.tsv. Nothing installed. Refuses (BUSY) if a game is on screen; stops and
# restarts the DEK menu itself. Env: OUT=960x720 FR=900 QFR=600 MODES="off fsr1 fsr3" PASSES="speed qc" FORCE=1
M=$(cd "$(dirname "$0")" && pwd); K=$M/fsr; L=${1:-$M/dek/os/bench.dek}; OUT=${OUT:-960x720}; R=$M/reports; mkdir -p $R; T=$R/dek_bench_$(hostname).tsv
if [ -n "${MU_GPU:-}" ]; then GPU=$MU_GPU; elif [ -d /sys/module/nouveau ] && grep -qs 0x10de /sys/class/drm/card*/device/vendor; then GPU=NVK; export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json; elif GPU=$(sh "$M/mu_vkcheck.sh" -g); then :; else GPU=llvmpipe; fi   # no Vulkan GPU: lavapipe (12/10)
dek=0; for p in $(pidof fsrvk); do if grep -q dekmenu /proc/$p/cmdline 2>/dev/null; then dek=1; elif [ -z "${FORCE:-}" ]; then echo "BUSY: a game is on screen (pid $p); FORCE=1 to override"; exit 2; fi; done
[ $dek = 1 ] && { kill "$(cat /tmp/mu_dek.pid 2>/dev/null)" 2>/dev/null; sleep 2; }
[ -s $T ] || printf 'when\thost\tcpu\tgpu\tplayer\ttitle\tpass\tmode\tin\tout\ttarget\tfps\tlow1\tgpu_ms\tgpu_busy\tcpu_pct\tlate\tframes\tstart_s\n' > $T
CPU=$(awk -F': ' '/^model name/{print $2; exit}' /proc/cpuinfo | sed 's/(R)//g; s/(TM)//g; s/ CPU//; s/ @.*//' | tr ' ' _); PS=$(sha256sum $K/fsrvk | cut -c1-12)
up() { cut -d' ' -f1 /proc/uptime; }
grep -v '^#' "$L" | while IFS='|' read -r name core content opt; do [ -n "$name" ] && [ -f "$K/$core" ] && [ -f "$K/$content" ] || { [ -n "$name" ] && echo "skip $name (not on this node)"; continue; }
	for pass in ${PASSES:-speed qc}; do for mode in ${MODES:-off fsr1 fsr3}; do
		case $mode in off) u=0 ;; fsr1) u=1 ;; fsr3) u=3 ;; esac; [ $pass = speed ] && { np=1; fr=${FR:-900}; } || { np=; fr=${QFR:-600}; }
		t0=$(up); line=$(env LD_LIBRARY_PATH=$K SPV=$K/spv XDG_RUNTIME_DIR=/tmp FONT=$K/font8x8.bin EMUSYS=$K/doom EMUOPT="$opt" MUTE=1 NOSTATS=1 WARM=1 \
			UP=$u FRAMES=$fr ${np:+NOPACE=1} TITLE=$name timeout 300 $K/fsrvk "$GPU" /tmp play "$K/$core" "$K/$content" ${OUT%x*} ${OUT#*x} 240 2>&1 | grep -a '^PLAY|'); t1=$(up)
		[ -n "$line" ] || { echo "FAIL $name $pass $mode"; continue; }
		echo "$line" | awk -F'|' -v w="$(date +%FT%T)" -v h="$(hostname)" -v c="$CPU" -v g="$GPU" -v p="$PS" -v n="$name" -v ps="$pass" -v m="$mode" -v t0="$t0" -v t1="$t1" '
			function num(s,  a, k) { k = split(s, a, " "); return a[k] }
			{ el = $17; sub(/ s$/, "", el); split($13, lt, " "); printf "%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%.2f\n", w, h, c, g, p, n, ps, m, $3, $4,
			  num($6), num($7), num($8), num($9), num($10), num($12), substr(lt[2], 1, index(lt[2], "/") - 1), substr(lt[2], index(lt[2], "/") + 1), (t1 - t0) - el }' >> $T
		tail -1 $T | cut -f6-8,12,13,19 | tr '\t' ' '
	done; done
done
[ $dek = 1 ] && (cd $M && DEK_BOOT=0 nohup sh mu_dek.sh > /tmp/mu_dek.out 2>&1 < /dev/null &)
echo "BENCH_DONE $T"
