#!/usr/bin/env python3
# mu_keyd.py: boot-time key listener (Dan 11/30 "render the c64 demo using gpu via mu-tiny if user hits the D key (S.H.I.F.T. D)").
# Reads every keyboard straight from /dev/input (no tty needed, the login prompt keeps working):
#   SHIFT+D  start the GPU demo (mu_demo_gl.py); pressed again while it runs, stop it
#   ESC      stop the demo
#   Chromebook top row: F9/F10 volume down/up (the player mutes on F8 and shows stats on `)
#   hold C, then hold M 4.2 s   camera + mic on/off, shared on the LAN (mu_cm.sh, "see 'em"); a spoken safety notice says so
# If the GPU demo fails to start (no GLES driver), the CPU framebuffer intro (mu_intro.py) plays instead.
import os, select, struct, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__))
EV = struct.Struct("llHHi"); KEY_D, KEY_ESC, SHIFTS = 32, 1, (42, 54)

PLAY = {2: "nes", 3: "sms", 4: "genesis", 5: "snes", 33: "freedoom", 46: "disc", 50: "menu"}   # 1 2 3 4 F C M

def keyboards():
    devs = []
    for ln in open("/proc/bus/input/devices"):
        if ln.startswith("H: Handlers="):
            h = ln.split("=", 1)[1].split()
            if "kbd" in h: devs += [f"/dev/input/{x}" for x in h if x.startswith("event")]
    return devs

fds = {}
def rescan():   # open keyboards not yet held (a reattached iLO/KVM/USB keyboard comes back)
    have = set(fds.values())
    for d in keyboards():
        if d not in have:
            try: fds[os.open(d, os.O_RDONLY | os.O_NONBLOCK)] = d
            except OSError: pass
rescan(); t_scan = time.time()
if not fds: sys.exit("mu_keyd: no keyboard")
shift = set(); demo = None; cdown = mdown = 0; cmfired = False
try: CB = open("/sys/class/dmi/id/sys_vendor").read().startswith("GOOGLE")   # Chromebook (Dan 12/04 "the volume up turns on the framerate")
except OSError: CB = False
def stop():
    global demo
    if demo and demo.poll() is None:
        demo.terminate()
        try: demo.wait(5)
        except subprocess.TimeoutExpired: demo.kill()
    demo = None
def start():
    global demo
    log = open(f"{HERE}/reports/demo_last.log", "w") if os.path.isdir(f"{HERE}/reports") else subprocess.DEVNULL
    if os.path.exists(f"{HERE}/fsr/fsrvk"):                 # SHIFT+D with FSR 3.1 when the kit carries it
        demo = subprocess.Popen([sys.executable, f"{HERE}/mu_demo_gl.py", "--fsr"], stdout=log, stderr=subprocess.STDOUT)
        time.sleep(4)
        if demo.poll() in (None, 0): return
    demo = subprocess.Popen([sys.executable, f"{HERE}/mu_demo_gl.py"], stdout=log, stderr=subprocess.STDOUT)
    time.sleep(1.5)
    if demo.poll() not in (None, 0):                      # GPU path died at once: fall back to the CPU intro
        demo = subprocess.Popen([sys.executable, f"{HERE}/mu_intro.py"], stdout=log, stderr=subprocess.STDOUT)
while True:
    r, _, _ = select.select(list(fds), [], [], 0.2 if mdown else 1.0)
    if time.time() - t_scan >= 5: rescan(); t_scan = time.time()
    if mdown and cdown and not cmfired and time.time() - mdown >= 4.2:   # C M easter egg (Dan 12/04): hold C, then hold M 4.2 s
        subprocess.Popen(["sh", f"{HERE}/mu_cm.sh", "toggle"]); cmfired = True
    if demo and demo.poll() is not None: demo = None
    for fd in r:
        try: data = os.read(fd, EV.size * 64)
        except BlockingIOError: continue
        except OSError: data = b""
        if not data:   # keyboard unplugged (iLO console closed, 12/12): a dead fd stays "ready" and spun a core; drop it
            os.close(fd); fds.pop(fd, None); continue
        for i in range(0, len(data) - EV.size + 1, EV.size):
            _, _, typ, code, val = EV.unpack_from(data, i)
            if typ != 1: continue
            if code in SHIFTS: (shift.add if val else shift.discard)(code); continue
            if CB and code in (67, 68) and val:              # Chromebook top row: F9 = volume down, F10 = volume up (held = repeats)
                subprocess.Popen(["amixer", "-q", "sset", "Master", "5%-" if code == 67 else "5%+", "unmute"], stderr=subprocess.DEVNULL); continue
            if code == 46 and not shift and val != 2: cdown = time.time() if val else 0; mdown = 0; continue   # C held ...
            if code == 50 and not shift and val != 2: mdown = time.time() if (val and cdown) else 0; cmfired = False; continue   # ... then M held
            if val != 1: continue
            if code == KEY_D and shift: stop() if demo else start()
            elif shift and code in PLAY and not demo:         # SHIFT+1..4 consoles, SHIFT+F Freedoom, SHIFT+C last disc; SHIFT+M the menu (players grab the keyboard)
                c = PLAY[code]; cmd = [sys.executable, f"{HERE}/cd/dekcd.py", "RUN", "--last"] if c == "disc" else [sys.executable, f"{HERE}/mu_menu.py"] if c == "menu" else ["sh", f"{HERE}/mu_play.sh", c]
                demo = subprocess.Popen(cmd, stdout=open(f"{HERE}/reports/play_last.log", "w") if os.path.isdir(f"{HERE}/reports") else subprocess.DEVNULL, stderr=subprocess.STDOUT); shift.clear()
            elif code == KEY_ESC: stop()
