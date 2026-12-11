#!/usr/bin/env python3
"""mu_menu.py: the launcher, on tty1. W/S or arrows or a number pick, A/D or LEFT/RIGHT size, M picture mode, ENTER plays, ESC leaves."""
import array, fcntl, json, os, re, select, struct, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); EV = struct.Struct("llHHi"); SIZES = ["MAX", "1440x1080", "960x720", "640x480", "480x360", "320x240"]
MODES = [("aug", "SCALE2X + FSR 1"), ("fsr1", "FSR 1"), ("fsr3", "FSR 3.1"), ("crt", "BURNED-IN CRT (F7 DEGAUSS)")]   # crt: Dan 12/04
last = ""   # result line of the last game or job (on its own line: in the comment above it never existed, NameError on draw, 12/09)
def items():
    L = [("NES  M.U.T.I.N.Y. CART", "nes"), ("SEGA MASTER SYSTEM", "sms"), ("GENESIS", "genesis"), ("SNES", "snes"), ("FREEDOOM", "freedoom"), ("SHIFT+D SHOW (FSR 3.1 FRAME GENERATION)", "show"), ("COMPUTE: HOW-TO + JOB LOG", "compute")]
    try:
        for f in sorted(os.listdir(f"{HERE}/dek/cd")):
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}\.DEKCDRW_", f):
                m = json.load(open(f"{HERE}/dek/cd/{f}")); L.append((f"DISC {f[:-9]}  ({m.get('disc')}{'' if m.get('disc') == 'dos' else ', not built yet'})", "disc:" + f[:-9]))
    except (OSError, ValueError): pass
    try:   # add-ons: ext/NAME/run.sh, title in ext/NAME/title
        for d in sorted(os.listdir(f"{HERE}/ext")):
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", d) and os.path.isfile(f"{HERE}/ext/{d}/run.sh"):
                L.append((re.sub(r"[^ -~]", "", open(f"{HERE}/ext/{d}/title").read().strip())[:50], "ext:" + d))
    except OSError: pass
    return L[:18]
def kbds():
    out = []
    for ln in open("/proc/bus/input/devices"):
        if ln.startswith("H: Handlers=") and "kbd" in ln.split("=", 1)[1].split():
            for x in re.findall(r"event\d+", ln):
                try: fd = os.open(f"/dev/input/{x}", os.O_RDONLY | os.O_NONBLOCK)
                except OSError: continue
                b = array.array("B", [0] * 96); fcntl.ioctl(fd, 0x80604521, b)
                if b[30 // 8] >> (30 % 8) & 1: out.append(fd)
                else: os.close(fd)
    return out
def grab(fds, on):
    for f in fds:
        try: fcntl.ioctl(f, 0x40044590, on)
        except OSError: pass
def lan_line():   # Dan 12/11: this node's uptime + how many mu nodes are READY for compute jobs (mu_lan.py writes /tmp/mu_lan.txt)
    def up(x):
        x = int(x)
        return "?" if x < 0 else f"{x // 60}M" if x < 3600 else f"{x // 3600}H{x % 3600 // 60:02d}" if x < 86400 else f"{x // 86400}D{x % 86400 // 3600:02d}H"
    me, peers = None, []
    try:
        for l in open("/tmp/mu_lan.txt"):
            f = l.split()
            if f[:1] == ["M"] and len(f) >= 3: me = f
            elif f[:1] == ["P"] and len(f) >= 4: peers.append(f)
    except (OSError, ValueError): pass
    ready = sum(1 for f in peers if len(f) >= 6 and f[5] == "READY" and int(f[3]) <= 10)
    names = " ".join(f"{re.sub(r'[^A-Z0-9.-]', '', f[1])[:12]}:{f[5][:1] if len(f) >= 6 else '?'}" for f in peers[:5])
    try: mine = f"UP {up(me[1])} {me[2]}" if me else f"UP {up(float(open('/proc/uptime').read().split()[0]))}"
    except (OSError, ValueError): mine = "UP ?"
    return f"{mine}   MU NODES READY {ready}/{len(peers)}  {names}"[:100]
def draw(tty, L, i, s, m):
    tty.write("\033[0m\033[2J\033[H\033[44;96m\n    **** M.U.T.I.N.Y. LAUNCHER ****\033[K\n\033[K\n")
    for n, (t, _) in enumerate(L): tty.write(("\033[46;97m" if n == i else "\033[44;96m") + f"    {n + 1:>2}  {t:<52}\033[44;96m\033[K\n")
    cm = subprocess.run(["sh", f"{HERE}/mu_cm.sh", "status"], capture_output=True, text=True).stdout.strip() or "?"
    tty.write(f"\033[K\n    SIZE  < {SIZES[s]} >     PICTURE (M)  {MODES[m][1]}     C SEE 'EM: " + ("\033[41;97m" if "on" in cm else "") + f"{cm.upper()}\033[44;96m\033[K\n\033[K\n    ENTER PLAYS   ESC LEAVES\033[K\n    IN A GAME: ESC QUITS (HOLD IT IN FREEDOOM AND DISCS)  F11 MUTES  F9 STATS  CTRL+ALT+Q ALWAYS QUITS\033[K\n    WSAD OR ARROWS MOVE  SPACE=B  L=A  J=Y  I=X  Q E=SHOULDERS  ENTER=START  TAB=SELECT\033[K\n    FREEDOOM: WSAD, ARROWS TURN, CTRL FIRE, SPACE OR E USE, SHIFT RUN, ESC MENU\033[K\n\033[K\n    {last[:150]}\033[K\n    {lan_line()}\033[K\n    READY.\033[0m\033[K\n"); tty.flush()
JOBS = [("NUMPY GFLOPS", "numpy"), ("STICK SPEED", "disk"), ("SMOKE TEST", "smoke"), ("PWNED + GPU COMPUTE", "pwned")]
def compute():   # Dan 12/06: compute instructions + job logs. Logs: MU-USER/jobs (any PC can open it), else MUDATA mu/jobs
    tty = open("/dev/tty1", "w"); fds = kbds(); grab(fds, 1); msg = ""
    try:
        while True:
            lst = subprocess.run(["sh", f"{HERE}/mu_job.sh", "list"], capture_output=True, text=True).stdout.splitlines()
            tty.write("\033[0m\033[2J\033[H\033[44;96m\n    **** COMPUTE ON THIS STICK ****\033[K\n\033[K\n")
            for n, (t, _) in enumerate(JOBS): tty.write(f"    {n + 1}  {t}\033[K\n")
            tty.write("\033[K\n    FROM SSH:  doas sh /media/mudata/mu/mu_job.sh gamut\033[K\n"
                      "      (smoke, pwned, disk, numpy, game fps bench, cpu ai)\033[K\n"
                      "    ANY COMMAND:  ... mu_job.sh run -- <command>\033[K\n"
                      "    ALL NODES AT ONCE (ORCHESTRATOR):  sh tools/mu_fleet.sh numpy\033[K\n\033[K\n")
            for x in lst[:17]: tty.write("    " + re.sub(r"[^ -~]", "", x)[:72] + "\033[K\n")
            tty.write(f"\033[K\n    \033[41;97m{msg[:70]}\033[44;96m\033[K\n    1-{len(JOBS)} RUNS A JOB   ESC BACK\033[K\n\033[J"); tty.flush()
            k = None
            while k is None:
                for f in select.select(fds, [], [])[0]:
                    d = os.read(f, EV.size * 64)
                    for j in range(0, len(d) - EV.size + 1, EV.size):
                        _, _, t, c, v = EV.unpack_from(d, j)
                        if t == 1 and v == 1 and (c == 1 or 2 <= c < 2 + len(JOBS)): k = c
            if k == 1: return
            name = JOBS[k - 2][1]; tty.write(f"    RUNNING {name.upper()} ...\033[K\n"); tty.flush()
            r = subprocess.run(["sh", f"{HERE}/mu_job.sh", name], capture_output=True, text=True, stdin=subprocess.DEVNULL)
            msg = (r.stdout.strip().splitlines() or ["no output"])[-1]
    finally:
        grab(fds, 0)
        for f in fds: os.close(f)
def go(k, s, m):
    global last; env = dict(os.environ)
    if k == "compute": compute(); last = "COMPUTE: LOGS IN MU-USER/JOBS"; return
    if os.path.ismount("/media/mu-user"): env["MU_OUT"] = "/media/mu-user"   # the whole stick's free space, for the tools
    if SIZES[s] != "MAX": env["SIZE_W"], env["SIZE_H"] = SIZES[s].split("x")
    cmd = [sys.executable, "-B", f"{HERE}/mu_demo_gl.py", "--fsr"] if k == "show" else [sys.executable, "-B", f"{HERE}/cd/dekcd.py", "RUN", k[5:]] if k.startswith("disc:") else ["sh", f"{HERE}/ext/{k[4:]}/run.sh", MODES[m][0]] if k.startswith("ext:") else ["sh", f"{HERE}/mu_play.sh", k, MODES[m][0]]
    with open("/tmp/mu_menu_run.log", "w") as f: p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, env=env)
    fds = kbds() if k == "show" else []; grab(fds, 1)
    while p.poll() is None:
        r = select.select(fds, [], [], .3)[0] if fds else time.sleep(.3) or []
        for f in r:
            d = os.read(f, EV.size * 64)
            for j in range(0, len(d) - EV.size + 1, EV.size):
                _, _, t, c, v = EV.unpack_from(d, j)
                if t == 1 and c == 1 and v == 1 and p.poll() is None: p.terminate()
    for f in fds: os.close(f)
    g = [x for x in open("/tmp/mu_menu_run.log", errors="replace").read().splitlines() if x.startswith(("PLAY|", "?")) or "DEMO FSR" in x]
    last = re.sub(r"[^ -~]", "", g[-1]) if g else "NO RESULT, SEE /TMP/MU_MENU_RUN.LOG"
def main():
    L = items(); i = s = m = 0; tty = open("/dev/tty1", "w")
    tty.write("\033[?25l"); fds = kbds(); grab(fds, 1); draw(tty, L, i, s, m)
    try:
        while True:
            for f in select.select(fds, [], [])[0]:
                try: d = os.read(f, EV.size * 64)
                except OSError: continue
                for j in range(0, len(d) - EV.size + 1, EV.size):
                    _, _, t, c, v = EV.unpack_from(d, j)
                    if t != 1 or v == 0 or (v == 2 and c not in (103, 108, 17, 31)): continue
                    if c == 1: return
                    if c in (103, 17): i = (i - 1) % len(L)
                    elif c in (108, 31): i = (i + 1) % len(L)
                    elif c in (105, 30): s = (s - 1) % len(SIZES)
                    elif c in (106, 32): s = (s + 1) % len(SIZES)
                    elif c == 50: m = (m + 1) % len(MODES)
                    elif c == 46: subprocess.run(["sh", f"{HERE}/mu_cm.sh", "toggle"])   # C: camera + mic on/off ("see 'em")
                    elif 2 <= c <= 10 and c - 2 < len(L): i = c - 2
                    elif c == 28:
                        grab(fds, 0)
                        for x in fds: os.close(x)
                        go(L[i][1], s, m); fds = kbds(); grab(fds, 1); draw(tty, L, i, s, m); break
                    else: continue
                    draw(tty, L, i, s, m)
                else: continue
                break
    finally:
        grab(fds, 0); tty.write("\033[0m\033[2J\033[H\033[?25h"); tty.flush(); os.system(f"cat {HERE}/reports/*.screen.txt > /dev/tty1 2>/dev/null")
if __name__ == "__main__": main()
