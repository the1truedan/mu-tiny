#!/bin/sh
# mu_results_pull.sh ADDRESS...: copy a µ-tiny node's results to this machine (Dan 12/10: "push results" between jobs).
# Takes MU-USER/jobs (job logs + index.tsv), the kit's reports/ and /tmp/*.out (ad hoc runs; /tmp is RAM and dies on reboot)
# into build/results/<host>/, same layout idea as mu_gamut_watch.sh. Only copies; nothing on the node is deleted.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); U=${MU_USER:-dtm}
for A in "$@"; do
	S="/usr/bin/ssh -n -o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR $U@$A"
	H=$($S hostname 2>/dev/null) || { echo "PULL_FAIL $A: no ssh"; continue; }
	O=$ROOT/build/results/$H; mkdir -p "$O/jobs" "$O/reports" "$O/tmp"
	$S 'D=/media/mu-user/jobs; [ -d $D ] || D=/media/mudata/mu/jobs; [ -d $D ] && tar -C $D -cf - .' | tar -C "$O/jobs" -xf - 2>/dev/null
	$S '[ -d /media/mudata/mu/reports ] && tar -C /media/mudata/mu/reports -cf - .' | tar -C "$O/reports" -xf - 2>/dev/null
	$S 'cd /tmp && ls *.out >/dev/null 2>&1 && tar -cf - *.out' | tar -C "$O/tmp" -xf - 2>/dev/null
	echo "PULLED $H ($A): jobs $(ls "$O/jobs" | wc -l | tr -d ' '), reports $(ls "$O/reports" | wc -l | tr -d ' '), tmp $(ls "$O/tmp" | wc -l | tr -d ' ') -> $O"
done
