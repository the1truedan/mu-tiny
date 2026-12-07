#!/bin/sh
# mu_gamut_watch.sh ADDRESS [WAIT_MIN]: wait for a µ-tiny stick to boot at ADDRESS (the stick kit at /media/mudata/mu with root in RAM; the box's own
# OS does not count, even an Alpine one like the NUC 12/06), wait for first-boot setup to finish, run the full test (mu_job.sh gamut) and copy the node's job
# logs to build/gamut/<host>/ (Dan 12/06: "one test mu-tiny full gamut test on mrgpu", Asus stick speeds + game fps).
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd); A=$1; W=${2:-180}; U=${MU_USER:-dtm}
S="ssh -n -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR $U@$A"
end=$(( $(date +%s) + W * 60 ))
until $S 'test -f /media/mudata/mu/mu_job.sh && [ "$(awk "\$2==\"/\"{print \$3; exit}" /proc/mounts)" = tmpfs ]' 2>/dev/null; do [ $(date +%s) -lt $end ] || { echo "NO_BOOT $A in $W min"; exit 1; }; sleep 15; done
echo "$(date +%T) µ-tiny up at $A: $($S hostname)"
end=$(( $(date +%s) + 40 * 60 ))
until $S 'test -f /media/mudata/mu/.setup_done' 2>/dev/null; do
	[ $(date +%s) -lt $end ] || { echo "SETUP_NOT_DONE in 40 min"; $S 'tail -20 /media/mudata/mu/firstboot.log'; exit 2; }; sleep 20; done
echo "$(date +%T) setup done; MU-USER: $($S 'df -h /media/mu-user 2>/dev/null | sed 1d' || echo none)"
$S 'doas -n true' || { echo "DOAS_NEEDS_PASSWORD: run on the node: doas sh /media/mudata/mu/mu_job.sh gamut"; exit 3; }
$S 'doas -n sh /media/mudata/mu/mu_job.sh gamut' 2>&1 | tail -12
H=$($S hostname); O=$ROOT/build/gamut/$H; mkdir -p "$O"
$S 'D=/media/mu-user/jobs; [ -d $D ] || D=/media/mudata/mu/jobs; tar -C $D -cf - .' | tar -C "$O" -xf - && echo "logs: $O ($(ls "$O" | wc -l) files)"
$S 'cat /media/mudata/mu/reports/$(hostname).txt' > "$O/pwned_report.txt" 2>/dev/null
echo GAMUT_WATCH_DONE
