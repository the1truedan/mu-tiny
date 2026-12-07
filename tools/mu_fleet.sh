#!/bin/sh
# mu_fleet.sh: run one job on every µ-tiny node at once and collect the results (Dan 12/06: "orchestration in parallel test
# for compute jobs (numpy test first)"). Same node list as mu_push.sh: arguments after --, else ~/.config/mu-tiny/dek_nodes.
#   sh tools/mu_fleet.sh numpy [-- user@host ...]      numpy fp32 matmul 1024/2048 GFLOPS + a correctness check, per node
#   sh tools/mu_fleet.sh run 'shell command' [-- ...]  any command, as the node user (doas inside it if needed)
#   sh tools/mu_fleet.sh job NAME [-- ...]             a mu_job.sh job on each node: numpy smoke pwned disk bench ai gamut
# Nodes with usb/mu_job.sh keep their own log of each run in MU-USER/jobs (Dan 12/06: job logs on the stick).
# Every node starts within the same second; each prints one line, prefixed by its host. Results: build/fleet/<job>_<time>.txt
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd); JOB=${1:-numpy}; shift || true; CMD=""
[ "$JOB" = run ] && { CMD=$1; shift; }; [ "$JOB" = job ] && { NAME=$1; shift; }
[ "${1:-}" = -- ] && shift; N="$*"
[ -n "$N" ] || N=$(grep -v '^ *#' "$HOME/.config/mu-tiny/dek_nodes" 2>/dev/null | tr '\n' ' ' || true)
[ -n "$(echo $N)" ] || { echo "no nodes"; exit 1; }
case $JOB in
numpy) CMD='python3 -I -c "
import numpy as np, time, os, socket
np.random.seed(0); r=[]
for n in (1024, 2048):
    a=np.random.rand(n,n).astype(np.float32); b=np.random.rand(n,n).astype(np.float32); a@b
    t=time.perf_counter(); k=3
    for _ in range(k): c=a@b
    dt=(time.perf_counter()-t)/k; r.append(\"%d:%.1f\" % (n, 2*n**3/dt/1e9))
x=np.random.rand(512,512); ok=np.allclose(np.linalg.solve(x, x@np.ones(512)), 1, atol=1e-6)
print(\"numpy\", np.__version__, \"cores\", os.cpu_count(), \"GFLOPS\", \" \".join(r), \"solve\", \"OK\" if ok else \"FAIL\")
"' ;;
run) [ -n "$CMD" ] || { echo "run needs a command"; exit 1; } ;;
job) CMD="doas -n sh /media/mudata/mu/mu_job.sh $NAME"; JOB=job_$NAME ;;
*) echo "jobs: numpy | run 'cmd' | job NAME"; exit 1 ;;
esac
# numpy through the node's mu_job.sh when it has one (the node keeps the log), else the inline python
[ "$JOB" = numpy ] && CMD="if [ -f /media/mudata/mu/mu_job.sh ] && doas -n true 2>/dev/null; then doas -n sh /media/mudata/mu/mu_job.sh numpy; else $CMD; fi"
mkdir -p "$ROOT/build/fleet"; O=$ROOT/build/fleet/${JOB}_$(date +%Y%m%d_%H%M%S).txt
for n in $N; do
	( r=$(ssh -n -o BatchMode=yes -o ConnectTimeout=6 "$n" "$CMD" 2>&1 | tail -3 | tr '\n' ' '); echo "$(echo "$n" | sed 's/.*@//') $(ssh -n -o BatchMode=yes -o ConnectTimeout=4 "$n" hostname 2>/dev/null) | $r" ) &
done | tee "$O"
wait; echo "saved $O"
