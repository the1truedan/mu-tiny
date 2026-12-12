#!/bin/sh
# mu_julia_test.sh: Julia-1 ("drunk Julia", Dan's nickname; SupersonicLabs 144M ModernBERT decision model) on this CPU (Dan 12/10).
# Runner = julia.c from grokcode prototypes/dekllm (static, -march=nehalem: SSE4.2 and up, no AVX needed). Weights julia1.jbin
# (381 MB f32/f16, exported 12/03) and tok.txt (4 tokenized decisions: 31, 67, 36 and 645 tokens) in <usb>/models/julia.
# Base and sober Julia (julia1_sober.jbin) when both are there. Times each decision 3 times at 1, 2 and all threads; prints ms per decision and the choice (same choices as the NUC/Asus/Acer).
set -u
HERE=$(cd "$(dirname "$0")" && pwd); J=${MU_JULIA:-$HERE/../models/julia}; [ -s "$J/julia1.jbin" ] || [ ! -s /media/mu-user/julia/julia1.jbin ] || J=/media/mu-user/julia; H=$(hostname); R=$HERE/reports/$H.julia.txt; mkdir -p "$HERE/reports"
[ -s "$J/julia1.jbin" ] && [ -s "$J/tok.txt" ] && [ -s "$J/julia_nhm_static" ] || { echo "JULIA not on this stick ($J)" | tee "$R"; exit 0; }
B=/tmp/mu_julia; cp "$J/julia_nhm_static" $B && chmod +x $B	# MU-USER (exFAT) cannot run programs, so run it from RAM
echo "== $H $(date '+%F %T') threads=$(nproc) cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ *//')" | tee "$R"
# both Julias when the stick has them (Dan 12/10 "sober julia test on all tinys"): base = julia1.jbin (official weights, "drunk"),
# sober = julia1_sober.jbin (Dan's fine-tune ftr160, RoPE theta 160000, exported 12/10 sha256 301963a1...). Same size, same cost.
for w in julia1 julia1_sober julia1_joannai; do [ -s "$J/$w.jbin" ] || { [ $w != julia1 ] && echo "JULIA ${w#julia1_}: $w.jbin not on this stick" | tee -a "$R"; continue; }
nm=base; [ $w = julia1_sober ] && nm=sober; [ $w = julia1_joannai ] && nm=joannai	# JOANNAI = S.T.E.P.F.O.R.D. round 1 (ftj, 12/10, sha256 6d539c55...), Dan 12/12
for th in 1 2 $(nproc); do
	grep -v '^#' "$J/tok.txt" | while read -r q ids mk; do
		best=; c=; n=$(echo "$ids" | tr ',' '\n' | grep -c .)
		for r in 1 2 3; do
			out=$(OMP_NUM_THREADS=$th $B "$J/$w.jbin" "$q" "$ids" "$mk" 2>&1)
			e=$(echo "$out" | awk '/^tokens/ {for (i = 1; i <= NF; i++) if ($i == "encoder") print $(i + 1)}'); c=$(echo "$out" | awk '/^choice/ {print $2}')
			[ -n "$e" ] && { [ -z "$best" ] || awk -v a="$e" -v b="$best" 'BEGIN {exit !(a < b)}'; } && best=$e
		done
		echo "JULIA $nm threads=$th tokens=$n best ${best:-?} ms choice ${c:-?}"
	done
done | sort -u -t' ' -k3,4 | tee -a "$R"
done
# right answers + confidence + C-vs-torch parity on Dan's 16 AgentsView test asks (node-local julia_test16.txt, 12/10)
OMP_NUM_THREADS=$(nproc) python3 -I "$HERE/mu_julia_score.py" $B "$J" 2>&1 | tee -a "$R" | grep '^JULIA16'
rm -f $B
echo "report: $R"
