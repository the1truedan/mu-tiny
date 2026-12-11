#!/bin/sh
# mu_watch.sh: run one job with a status ping, a no-progress catch and a hard timeout (Dan 12/10: "add timeout handler,
# print results during - like a status ping, add handlers and watchers with low footprint to catch the timeouts with
# no progress"). BusyBox ash, no python, one sleep loop: costs a few /proc reads a ping.
#
#   sh mu_watch.sh [-n NAME] [-t HARD_S] [-s STALL_S] [-p PING_S] -- CMD ARGS...
#
# Output of CMD goes to this script's stdout/stderr (step() in mu_job.sh points that at the job log).
# Every PING_S (60): one line "WATCH|ping NAME 120s out=+4.1k cpu=37s gpu=ok last: <last output line>" into the same
#   output, and the same line into /run/mu-watch/NAME.status (the menu / mu_caps_fleet can read it).
# Progress = the output grew, or the job's process tree used more CPU. No progress for STALL_S (900) -> stop, rc 125.
# A new kernel line about a GPU hang (i915 GPU HANG, nouveau channel killed, amdgpu ring timeout) cuts STALL_S to 60:
#   the 12/10 GT 745M and HD 4400 runs sat on a dead GPU until the outer timeout.
# HARD_S (7200) -> stop, rc 124. Stop = TERM to the whole tree, KILL 10 s later. Last line names what happened.
N=job; T=${MU_HARD:-7200}; S=${MU_STALL:-900}; P=${MU_PING:-60}
while [ $# -gt 0 ]; do case $1 in
	-n) N=$2; shift 2 ;; -t) T=$2; shift 2 ;; -s) S=$2; shift 2 ;; -p) P=$2; shift 2 ;; --) shift; break ;; *) break ;; esac; done
[ $# -gt 0 ] || { echo "usage: mu_watch.sh [-n NAME] [-t HARD_S] [-s STALL_S] [-p PING_S] -- CMD..." >&2; exit 2; }
W=/run/mu-watch; mkdir -p $W 2>/dev/null || W=/tmp/mu-watch; mkdir -p $W
O=$W/$N.$$.out; ST=$W/$N.status
HANG='GPU HANG|channel [0-9]+ killed|ring .* timeout|job timeout|device lost|DeviceLost|context reset due to GPU hang'
dm0=$(dmesg 2>/dev/null | wc -l)

"$@" > "$O" 2>&1 < /dev/null &
C=$!
# tail the job output through to our stdout as it comes (status pings land between lines, in order enough)
tail -f -n +1 "$O" 2>/dev/null & TL=$!

tree() {	# pids of C and every descendant, from /proc/*/stat ppid
	t=" $1 "; ch=1
	while [ $ch = 1 ]; do ch=0
		for s in /proc/[0-9]*/stat; do { read -r p _ _ pp _ < "$s"; } 2>/dev/null || continue
			case "$t" in *" $pp "*) case "$t" in *" $p "*) ;; *) t="$t$p "; ch=1 ;; esac ;; esac
		done
	done; echo $t; }
cpu() {	# CPU seconds (user+sys, clock ticks / 100) of the tree
	c=0; for p in $(tree $C); do
		set -- $( { sed 's/^.*) //' /proc/$p/stat; } 2>/dev/null); [ $# -ge 13 ] && c=$((c + ${12} + ${13})); done
	echo $((c / 100)); }
stop() {	# $1 = why, $2 = rc
	ps=$(tree $C); kill -TERM $ps 2>/dev/null; i=0
	while [ $i -lt 10 ] && kill -0 $C 2>/dev/null; do sleep 1; i=$((i + 1)); done
	kill -KILL $(tree $C) $ps 2>/dev/null; wait $C 2>/dev/null
	sleep 1; kill $TL 2>/dev/null
	m="WATCH|$1 $N after $(( $(date +%s) - t0 ))s; last: $(tail -n 1 "$O" 2>/dev/null | tr -d '\r' | cut -c1-140)"
	echo "$m"; echo "$m" > "$ST"; rm -f "$O"; exit $2; }
trap 'stop "INTERRUPTED (signal)" 130' INT TERM HUP

t0=$(date +%s); lastp=$t0; b0=0; c0=0; hung=""
while kill -0 $C 2>/dev/null; do
	k=0; while [ $k -lt $P ] && kill -0 $C 2>/dev/null; do sleep 2; k=$((k + 2)); done
	kill -0 $C 2>/dev/null || break
	now=$(date +%s); el=$((now - t0))
	b=$(wc -c < "$O" 2>/dev/null || echo 0); c=$(cpu)
	[ "$b" -gt "$b0" ] || [ "$c" -gt "$c0" ] && lastp=$now
	[ -z "$hung" ] && hung=$(dmesg 2>/dev/null | tail -n +$((dm0 + 1)) | grep -iE "$HANG" | tail -1 | cut -c1-120)
	lim=$S; [ -n "$hung" ] && [ $S -gt 60 ] && lim=60
	m="WATCH|ping $N ${el}s out=+$((b - b0))B cpu=${c}s idle=$((now - lastp))s gpu=${hung:+HANG}${hung:-ok} last: $(tail -n 1 "$O" 2>/dev/null | tr -d '\r' | cut -c1-100)"
	echo "$m"; echo "$m" > "$ST"; b0=$b; c0=$c
	[ $el -ge $T ] && stop "TIMEOUT (hard ${T}s)" 124
	[ $((now - lastp)) -ge $lim ] && stop "STALL (no output or CPU for $((now - lastp))s${hung:+; kernel: $hung})" 125
done
wait $C; rc=$?
sleep 1; kill $TL 2>/dev/null
m="WATCH|done $N rc=$rc after $(( $(date +%s) - t0 ))s"; echo "$m"; echo "$m" > "$ST"; rm -f "$O"; exit $rc
