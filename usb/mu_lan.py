#!/usr/bin/env python3
"""mu_lan.py: who else is on the LAN, for the DEK menu's VHS tape ("DAYS LATE = N", Dan 12/02) and DANPARTY.
Every node running it says "MUTINY1 <hostname>" by UDP broadcast every 5 s and listens for the others.
Every 30 s it asks each candidate Tdarr server (TDARR list + every peer seen) for its status and node count.
Writes /tmp/mu_lan.txt (atomic) every 2 s, read by dekmenu once a second:
  P <HOST> <ip> <seconds since last heard>
  T <host:port> <nodes or ?>
One process, stdlib only, sleeps in select(): no measurable CPU. Peer names are untrusted: A-Z 0-9 - . only, 24 chars.
Env: MU_LAN_PORT=47474  TDARR="192.168.1.2:8266 other:8266"  MU_LAN_OUT=/tmp/mu_lan.txt
Run: python3 -I mu_lan.py   (mu_dek.sh starts it once; /tmp/mu_lan.pid keeps it single)"""
import json, os, re, select, socket, sys, time, urllib.request

PORT = int(os.environ.get("MU_LAN_PORT", "47474"))
OUT = os.environ.get("MU_LAN_OUT", "/tmp/mu_lan.txt")
TDARR = os.environ.get("TDARR", "192.168.1.2:8266").split()
SAY, WRITE, TD, GONE = 5, 2, 30, 20     # seconds: beacon, file, Tdarr check, forget a silent peer

def clean(s): return re.sub(r"[^A-Z0-9.-]", "", s.upper())[:24] or "?"

def tdarr(hp):
    try:
        with urllib.request.urlopen(f"http://{hp}/api/v2/status", timeout=1) as r:
            if r.status != 200: return None
    except Exception: return None
    try:   # node list: untested against a live server, so a failure shows "?" not a wrong count
        with urllib.request.urlopen(f"http://{hp}/api/v2/get-nodes", timeout=1) as r:
            n = json.loads(r.read(1 << 20)); return str(len(n)) if isinstance(n, (dict, list)) else "?"
    except Exception: return "?"

def main():
    pid = "/tmp/mu_lan.pid"
    try:
        old = int(open(pid).read()); os.kill(old, 0)
        if b"mu_lan" in open(f"/proc/{old}/cmdline", "rb").read(): return 0   # already running
    except (OSError, ValueError): pass
    open(pid, "w").write(str(os.getpid()))
    me = clean(socket.gethostname())
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    s.bind(("", PORT))
    peers, clusters = {}, {}     # ip -> (host, last heard); host:port -> nodes
    t_say = t_write = t_td = 0.0
    while True:
        now = time.monotonic()
        if now >= t_say:
            try: s.sendto(f"MUTINY1 {me}".encode(), ("255.255.255.255", PORT))
            except OSError: pass     # no network yet: keep trying
            t_say = now + SAY
        if now >= t_td:
            clusters = {}
            for hp in dict.fromkeys(TDARR + [f"{ip}:8266" for ip in peers]):
                n = tdarr(hp)
                if n is not None: clusters[hp] = n
            t_td = time.monotonic() + TD
        if now >= t_write:
            for ip in [ip for ip, (_, t) in peers.items() if now - t > GONE]: del peers[ip]
            lines = [f"P {h} {ip} {int(now - t)}" for ip, (h, t) in sorted(peers.items())[:16]]
            lines += [f"T {re.sub(r'[^A-Za-z0-9.:-]', '', hp)[:32]} {n}" for hp, n in list(clusters.items())[:8]]
            tmp = OUT + ".new"
            with open(tmp, "w") as f: f.write("\n".join(lines) + "\n")
            os.replace(tmp, OUT); t_write = now + WRITE
        if select.select([s], [], [], 1.0)[0]:
            data, (ip, _) = s.recvfrom(64)
            m = re.fullmatch(rb"MUTINY1 (\S{1,40})", data)
            if m and (ip in peers or len(peers) < 64) and clean(m.group(1).decode("ascii", "replace")) != me: peers[ip] = (clean(m.group(1).decode("ascii", "replace")), time.monotonic())

if __name__ == "__main__":
    sys.exit(main())
