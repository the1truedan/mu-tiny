#!/usr/bin/env python3
"""mu_caps_fleet.py: gather every µ node's compute report (usb/mu_caps.py) into one fleet table for M.A.N.A.G.E.R.
(Dan 12/10: "mu-tiny orchestration via M.A.N.A.G.E.R. calling once all the tests run").

Each node runs mu_caps.py fresh (it reads the node's own job logs, so run `mu_fleet.sh job gamut` first for numbers),
then this pulls its <host>.caps.json and writes:
  build/fleet/caps/<host>.json   one per node, as the node wrote it
  build/fleet/caps/fleet.json    {tool: {"measured": [{host, why}], "ready": [...], "no": [...]}, "nodes": {...}}
  build/fleet/caps/FLEET.md      the same as a table: which box to send each kind of job to
Nodes: arguments (user@host ...), else ~/.config/mu-tiny/dek_nodes, plus --scan (192.168.1.0/24, port 22, any host
whose hostname has a µ name like 7G-DELL-...-NOHDD-xxxxxx). Hardware ids and speeds only: nothing personal is pulled.

  python3 tools/mu_caps_fleet.py --scan
  python3 tools/mu_caps_fleet.py dtm@192.168.1.117 dtm@192.168.1.221
"""
import concurrent.futures as cf, json, os, re, socket, subprocess, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "build", "fleet", "caps")
SSH = ["/usr/bin/ssh", "-n", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", "-o", "UserKnownHostsFile=/dev/null",
       "-o", "StrictHostKeyChecking=accept-new", "-o", "LogLevel=ERROR"]
MU_NAME = re.compile(r"^\d+G-.+-[0-9a-f]{6}$")
REMOTE = ('K=$( [ -f /media/mudata/mu/mu_caps.py ] && echo /media/mudata/mu ); [ -n "$K" ] || { echo NO_CAPS; exit 0; }; '
          'doas -n python3 -I $K/mu_caps.py >/dev/null 2>&1; cat $K/reports/$(hostname).caps.json')


def scan(net="192.168.1"):
    def probe(i):
        try:
            socket.create_connection((f"{net}.{i}", 22), timeout=0.6).close()
        except OSError:
            return None
        h = subprocess.run(SSH + [f"dtm@{net}.{i}", "hostname"], capture_output=True, text=True, timeout=15).stdout.strip()
        return f"dtm@{net}.{i}" if MU_NAME.match(h) else None
    with cf.ThreadPoolExecutor(64) as ex:
        return [n for n in ex.map(probe, range(2, 255)) if n]


def pull(node):
    try:
        out = subprocess.run(SSH + [node, REMOTE], capture_output=True, text=True, timeout=120).stdout
        return node, (json.loads(out) if out.strip().startswith("{") else out.strip()[:80] or "no answer")
    except Exception as e:
        return node, f"error: {e}"[:80]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    cfg = os.path.expanduser("~/.config/mu-tiny/dek_nodes")
    nodes = args or ([l.strip() for l in open(cfg) if l.strip() and not l.startswith("#")] if os.path.exists(cfg) else [])
    if "--scan" in sys.argv:
        nodes = sorted(set(nodes) | set(scan()))
    os.makedirs(OUT, exist_ok=True)
    with cf.ThreadPoolExecutor(16) as ex:
        res = dict(ex.map(pull, nodes))
    fleet, info = {}, {}
    for node, r in res.items():
        if not isinstance(r, dict):
            print(f"SKIP {node}: {r}")
            continue
        h = r["host"]
        json.dump(r, open(os.path.join(OUT, h + ".json"), "w"), indent=1)
        info[h] = {"addr": node, "cpu": r["cpu"]["model"], "threads": r["cpu"]["threads"], "ram_free_mb": r["ram"]["available_mb"],
                   "gpu": "; ".join(g["name"] for g in r["gpus"]), "kit": r.get("kit"), "when": r["when"]}
        for t in r["tools"]:
            fleet.setdefault(t["tool"], {"use": t["use"], "measured": [], "ready": [], "no": []})[t["status"]].append(
                {"host": h, "why": t["why"]})
    json.dump({"made": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "nodes": info, "tools": fleet},
              open(os.path.join(OUT, "fleet.json"), "w"), indent=1)
    short = {h: h.split("-")[1] + "-" + h.split("-")[2] for h in info} if info else {}
    L = [f"# µ fleet compute table ({time.strftime('%Y-%m-%d %H:%M')}, {len(info)} nodes)", "",
         "| Node | Address | CPU | Free RAM | GPU |", "|---|---|---|---|---|"]
    L += [f"| {short[h]} | {i['addr'].split('@')[-1]} | {i['cpu'][:40]} ({i['threads']}t) | {i['ram_free_mb']} MB | {i['gpu'][:50]} |"
          for h, i in sorted(info.items())]
    L += ["", "| Tool | What for | Measured on | Ready (untested) on | Not possible on |", "|---|---|---|---|---|"]
    for tool, v in sorted(fleet.items(), key=lambda kv: (-len(kv[1]["measured"]), -len(kv[1]["ready"]), kv[0])):
        f = lambda xs, why=False: "; ".join(short[x["host"]] + (f" ({x['why'][:45]})" if why else "") for x in xs) or "-"
        L.append(f"| {tool} | {v['use'][:60]} | {f(v['measured'], True)} | {f(v['ready'])} | {f(v['no'])} |")
    open(os.path.join(OUT, "FLEET.md"), "w").write("\n".join(L) + "\n")
    print("\n".join(L))
    print(f"\nCAPS_FLEET nodes={len(info)} tools={len(fleet)} out={OUT}/fleet.json")


if __name__ == "__main__":
    sys.exit(main())
