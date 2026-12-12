#!/usr/bin/env python3
"""mu_julia_score.py RUNNER DIR: is Julia right, how sure is she, and does the C runner match torch? (Dan 12/10: "have the
answers then to verify confidence and correctness ... accountability vs no reference")

DIR/julia_test16.txt (node-local, never in the repo or image: Dan's own AgentsView asks): one decision per line,
  "q ids markers | gold | torch FP32 logits base | torch FP32 logits sober"
The options are the AgentsView vector-search candidates in search order, so option 0 is search's own top pick; gold is the
session that answered the ask. For each Julia (DIR/julia1.jbin = base, DIR/julia1_sober.jbin = sober) it prints:
  right      choices that hit gold, next to search alone (gold == 0)
  p_gold     mean probability she gives the right session (confidence where it counts)
  sure       decisions with top1 >= 0.5, and how many of those were right (is her confidence worth trusting)
  parity     max |C logit - torch logit| over all options (the runner, not the model: should be ~1e-2 or less)
One line per Julia starting JULIA16, plus a per-decision table in the report.
"""
import json, os, subprocess, sys

B, D = sys.argv[1], sys.argv[2]
T = os.path.join(D, "julia_test16.txt")
if not os.path.exists(T):
    print("JULIA16 no julia_test16.txt on this node (answers file is node-local)"); sys.exit(0)
rows = []
for l in open(T):
    if l.startswith("#") or not l.strip(): continue
    a, g, rb, rs = (x.strip() for x in l.split("|"))
    q, ids, mk = a.split()
    rows.append((q, ids, mk, int(g), [float(x) for x in rb.split()], [float(x) for x in rs.split()]))
search = sum(r[3] == 0 for r in rows)
for name, w, ri in (("base", "julia1.jbin", 4), ("sober", "julia1_sober.jbin", 5), ("joannai", "julia1_joannai.jbin", None)):	# JOANNAI (Dan 12/12): no torch reference, parity n/a
    jb = os.path.join(D, w)
    if not os.path.exists(jb): print(f"JULIA16 {name}: {w} not on this node"); continue
    right = sure = sure_right = 0; pg = []; par = 0.0; per = []
    for i, (q, ids, mk, g, *refs) in enumerate(rows):
        o = subprocess.run([B, jb, q, ids, mk, "--json"], capture_output=True, text=True, timeout=600).stdout
        j = json.loads(next(x for x in o.splitlines() if x.startswith("{")))
        c, p = j["choice"], j["probs"]
        if ri is not None: par = max(par, max(abs(a - b) for a, b in zip(j["logits"], refs[ri - 4])))
        right += c == g; pg.append(p[g]); s = j["top1"] >= 0.5; sure += s; sure_right += s and c == g
        per.append(f"  #{i + 1:>2} gold {g} pick {c} {'OK ' if c == g else 'MISS'} p_gold {p[g]:.3f} top1 {j['top1']:.3f} margin {j['margin']:.3f}")
    print(f"JULIA16 {name} right {right}/{len(rows)} (search alone {search}/{len(rows)}) p_gold {sum(pg) / len(pg):.3f} "
          f"sure {sure} of which right {sure_right} parity {f'{par:.4f}' if ri is not None else 'n/a'}")
    print("\n".join(per))
