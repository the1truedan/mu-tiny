#!/usr/bin/env python3
"""mu_fbguard.py: one program draws on a node's screen at a time, or the node power-cycles (Dan 12/04: "no seizure enducing.
hard stop. if noticed. powercycle and fix next boot. this can't happpen in a demo at spectrum store before a stranger").

Two programs writing /dev/fb0 at once (e.g. a test started over the DEK menu) make the panel flash between two images.
Root loop, 4 checks a second (a /proc scan, a few ms on the Celeron):
  1. A writer = a process with /dev/fb0 open for writing or mapped writable. Readers (screen grabs) do not count.
  2. Two or more writers on two checks in a row (0.5 s): SIGKILL the newest one (the intruder; the screen keeps what was there).
  3. Still two or more 1 s later: write the incident to <kit>/reports/fbguard.tsv and <kit>/fbguard_reboot, sync, reboot -f.
Next boot (fix): the reboot itself clears the double draw. The boot run logs the incident; if the guard rebooted on two boots in
a row, menu_at_boot is renamed to menu_at_boot.fbguard so the node comes up on the plain text console until someone looks.
Dry run (no kill, no reboot, log only): touch <kit>/fbguard_dry, or MU_FBGUARD_DRY=1. Log tag: mu_fbguard.
"""
import os, signal, subprocess, sys, time
M = os.path.dirname(os.path.abspath(__file__)); R = f"{M}/reports"; FLAG = f"{M}/fbguard_reboot"; ME = os.getpid()


def log(msg):
    subprocess.run(["logger", "-t", "mu_fbguard", msg])
    os.makedirs(R, exist_ok=True)
    with open(f"{R}/fbguard.tsv", "a") as f: f.write(f"{time.strftime('%FT%T')}\t{os.uname().nodename}\t{msg}\n")


def cmd(p):
    try: return open(f"/proc/{p}/cmdline", "rb").read().replace(b"\0", b" ").decode(errors="replace").strip()[:100]
    except OSError: return "?"


def started(p):
    try: return int(open(f"/proc/{p}/stat").read().rsplit(")", 1)[1].split()[19])
    except (OSError, IndexError, ValueError): return 0


def writers():
    out = []
    for p in os.listdir("/proc"):
        if not p.isdigit() or int(p) == ME: continue
        w = False
        try:
            for fd in os.listdir(f"/proc/{p}/fd"):
                try:
                    if os.readlink(f"/proc/{p}/fd/{fd}") != "/dev/fb0": continue
                    fl = int(open(f"/proc/{p}/fdinfo/{fd}").read().split("flags:")[1].split()[0], 8)
                    if fl & 3: w = True; break                      # O_WRONLY or O_RDWR
                except (OSError, IndexError, ValueError): pass
            if not w:
                for ln in open(f"/proc/{p}/maps"):
                    if ln.rstrip().endswith("/dev/fb0") and ln.split()[1][1] == "w": w = True; break
        except OSError: continue
        if w: out.append(int(p))
    # a child holding the parent's inherited fb0 handle is the same draw, not an intruder: fsrvk opens /dev/fb0 without
    # O_CLOEXEC and then starts aplay, which the guard killed as a second writer (E6410 12/09, the menu lost its sound)
    def ppid(q):
        try: return int(open(f"/proc/{q}/stat").read().rsplit(")", 1)[1].split()[1])
        except (OSError, IndexError, ValueError): return 0
    def under(q, ws):
        q = ppid(q)
        while q > 1:
            if q in ws: return True
            q = ppid(q)
        return False
    return [q for q in out if not under(q, out)]


def boot_check():
    if not os.path.exists(FLAG): return
    try: n = int(open(FLAG).read().split()[0])
    except (OSError, ValueError, IndexError): n = 1
    log(f"BOOT after guard power-cycle #{n} in a row: {open(FLAG).read().strip()[:200]}")
    if n >= 2 and os.path.exists(f"{M}/menu_at_boot"):
        os.rename(f"{M}/menu_at_boot", f"{M}/menu_at_boot.fbguard")
        log("two guard reboots in a row: menu_at_boot -> menu_at_boot.fbguard (text console boot until someone looks)")
    os.rename(FLAG, FLAG + ".last")
    open(FLAG + ".count", "w").write(str(n))


BEAT = f"{R}/{os.uname().nodename}.beat"


def beat():
    """one line, rewritten every minute on the stick (root is tmpfs, so syslog dies with a crash): after a reboot nobody asked
    for, the last line says when the old boot stopped and how hot and busy it was (Inspiron rebooted on its own 12/10, no trace)"""
    t = []
    for z in os.listdir("/sys/class/thermal") if os.path.isdir("/sys/class/thermal") else []:
        try: t.append(int(open(f"/sys/class/thermal/{z}/temp").read()) // 1000)
        except (OSError, ValueError): pass
    for h in os.listdir("/sys/class/hwmon") if os.path.isdir("/sys/class/hwmon") else []:
        try: t.append(int(open(f"/sys/class/hwmon/{h}/temp1_input").read()) // 1000)
        except (OSError, ValueError): pass
    try: up = int(float(open("/proc/uptime").read().split()[0])); ld = " ".join(open("/proc/loadavg").read().split()[:3])
    except (OSError, ValueError): up, ld = 0, "?"
    try: mem = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo")}; free = mem.get("MemAvailable", 0) // 1024
    except (OSError, ValueError, IndexError): free = -1
    busy = []
    for p in os.listdir("/proc"):
        if p.isdigit():
            c = cmd(int(p))
            if any(k in c for k in ("fsrvk", "mu_job", "llama", "whisper", "docker run", "ffmpeg", "mu_play")): busy.append(c[:50])
    try:
        os.makedirs(R, exist_ok=True)
        with open(BEAT + ".tmp", "w") as f:
            f.write(f"{time.strftime('%FT%T')}\tup {up}s\ttemp_max {max(t) if t else '?'}C\tload {ld}\tmem_free {free}MB\t{' | '.join(busy[:4])}\n")
        os.replace(BEAT + ".tmp", BEAT)
    except OSError: pass


def last_boot():
    """at boot: the old boot's last heartbeat goes to reports/boots.tsv next to this boot's start (clean or not: a clean
    shutdown leaves a 'stop' line from mu_fbguard's SIGTERM; no stop line before a new boot = it died or lost power)"""
    try: old = open(BEAT).read().strip()
    except OSError: old = "no heartbeat"
    with open(f"{R}/boots.tsv", "a") as f: f.write(f"{time.strftime('%FT%T')}\t{os.uname().nodename}\tBOOT\tlast beat of the boot before: {old}\n")


def main():
    dry = os.environ.get("MU_FBGUARD_DRY") == "1" or os.path.exists(f"{M}/fbguard_dry")
    boot_check()
    try: last_boot()
    except OSError: pass
    def stop(*_):
        try:
            with open(f"{R}/boots.tsv", "a") as f: f.write(f"{time.strftime('%FT%T')}\t{os.uname().nodename}\tstop\tclean (guard got SIGTERM)\n")
        except OSError: pass
        sys.exit(0)
    signal.signal(signal.SIGTERM, stop)
    seen = 0; boot_t = time.monotonic(); nb = 0
    while True:
        if time.monotonic() >= nb: beat(); nb = time.monotonic() + 60
        if os.path.exists(f"{FLAG}.count") and time.monotonic() - boot_t > 600: os.remove(f"{FLAG}.count")   # 10 clean minutes
        ws = writers()
        seen = seen + 1 if len(ws) > 1 else 0
        if seen >= 2:
            ws.sort(key=started); new = ws[-1]
            log(f"DOUBLE DRAW {len(ws)} writers: " + " | ".join(f"{p} {cmd(p)}" for p in ws) + f"; kill newest {new}{' (dry)' if dry else ''}")
            if not dry:
                try: os.kill(new, signal.SIGKILL)
                except OSError: pass
            time.sleep(1)
            ws = writers()
            if len(ws) > 1:
                why = " | ".join(f"{p} {cmd(p)}" for p in ws)
                if dry: log(f"STILL {len(ws)} writers after kill, would power-cycle (dry): {why}")
                else:
                    try: n = int(open(f"{FLAG}.count").read()) + 1
                    except (OSError, ValueError): n = 1
                    open(FLAG, "w").write(f"{n} {time.strftime('%FT%T')} {why}\n")
                    log(f"STILL {len(ws)} writers after kill: power-cycle now ({why})")
                    os.sync(); subprocess.run(["reboot", "-f"])
            seen = 0
        time.sleep(0.25)


if __name__ == "__main__":
    sys.exit(main())
