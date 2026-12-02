#!/bin/sh
# dek_batch.sh [node ...]: run dek_bench.sh on every node at once, pull the TSVs, write BEST.md (Dan 12/02).
# Nodes: args, else ~/.config/mu-tiny/dek_nodes (here: the Acer, Intel Broadwell, and the Asus, Kepler GT 745M). Pass OUT/FR/QFR/MODES/PASSES through the environment.
H=$(cd "$(dirname "$0")/.." && pwd); D=$H/docs/bench; mkdir -p $D; NODES=${*:-$(cat ~/.config/mu-tiny/dek_nodes 2>/dev/null)}; [ -n "$NODES" ] || { echo "nodes: args or ~/.config/mu-tiny/dek_nodes (user@host per line)"; exit 1; }; M=/media/mudata/mu
for n in $NODES; do (
	ssh -o ConnectTimeout=8 $n "doas mkdir -p $M/dek/os $M/reports && doas chown dtm $M/dek $M/dek/os $M/reports" &&
	scp -q $H/usb/dek_bench.sh $n:$M/ && scp -q $H/usb/dek/os/bench.dek $n:$M/dek/os/ &&
	ssh $n "doas env OUT=${OUT:-960x720} FR=${FR:-900} QFR=${QFR:-600} MODES='${MODES:-off fsr1 fsr3}' PASSES='${PASSES:-speed qc}' sh $M/dek_bench.sh" > $D/run_${n#*@}.log 2>&1
	scp -q "$n:$M/reports/dek_bench_*.tsv" $D/ ; echo "done $n: $(tail -1 $D/run_${n#*@}.log)" ) & done; wait
python3 -I - "$D" <<'P'
import csv, glob, os, sys
d = sys.argv[1]; rows = []
for f in glob.glob(f"{d}/dek_bench_*.tsv"): rows += list(csv.DictReader(open(f), delimiter="\t"))
last = {}
for r in rows: last[(r["host"], r["title"], r["pass"], r["mode"])] = r          # newest row wins
Q = {"fsr3": 3, "fsr1": 2, "off": 1}; out = ["# DEK speed run + FPS QC (newest run per row)", "", "Same 960x720 output on every node. speed = uncapped, same frames each row; qc = paced at the title's rate.", "",
     "| node | title | mode | speed fps | qc fps | qc 1% low | target | late | GPU ms | start s |", "|---|---|---|---|---|---|---|---|---|---|"]
best = {}
for (h, t, p, m), r in sorted(last.items()):
    if p != "qc": continue
    s = last.get((h, t, "speed", m), {}); f = lambda x: float(x or 0)
    out.append(f"| {h} | {t} | {m} | {s.get('fps','')} | {r['fps']} | {r['low1']} | {r['target']} | {r['late']}/{r['frames']} | {r['gpu_ms']} | {r['start_s']} |")
    ok = f(r["fps"]) >= 0.97 * f(r["target"]) and f(r["low1"]) >= 0.85 * f(r["target"])
    k = (h, t); score = (ok, Q.get(m, 0) if ok else f(r["fps"]))
    if k not in best or score > best[k][0]: best[k] = (score, m, r)
out += ["", "## Best setup per node and title", "Best = the sharpest mode (FSR 3.1 > FSR 1 > off) that holds 97% of the title's rate with a 1% low of at least 85%; if none holds, the fastest.", "",
        "| node | title | best | qc fps / target | why |", "|---|---|---|---|---|"]
for (h, t), (sc, m, r) in sorted(best.items()):
    out.append(f"| {h} | {t} | **{m}** | {r['fps']} / {r['target']} | {'holds rate' if sc[0] else 'nothing holds rate: fastest'} |")
open(f"{d}/BEST.md", "w").write("\n".join(out) + "\n"); print("\n".join(out[-(len(best) + 2):]))
P
