#!/usr/bin/env python3
"""dekcd.py: DECK_CDRW and DECK_MODZ. Runs a disc image you own, from RAM or from the stick, with your mods layered on top.
  dekcd ADD disc.iso [--to DIR] [--name NAME] [--exe GAME.EXE]   hash it and file it (default: <usb>/mu/dek/cd)
  dekcd LIST | INFO NAME | RUN NAME [--exe X] [--mode fsr1|aug] [--from ram|stick] [--seconds N] | RUN --last
  mods: put files in <usb>/mu/dek/modz/NAME/<mod>/ (same layout as the disc). Later names win. The disc itself is never written.
  saves: <usb>/mu/dek/saves/NAME/. Hash checked before every run. Title runs in a container: no network, no capabilities, read-only.
Built: DOS discs (DOSBox). Detected but not built: Windows discs, bootable discs. No discs included."""
import hashlib, json, os, re, shutil, struct, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); MU = os.path.dirname(HERE); K = f"{MU}/fsr"
CD, MODZ, SAVES, RUN = f"{MU}/dek/cd", f"{MU}/dek/modz", f"{MU}/dek/saves", "/run/dekcd"
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}"); EXE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_$~!#%&'()@^{}-]{0,7}\.(EXE|COM|BAT)", re.I); SEC = 2048
def die(m): print("?" + m + "\nREADY."); sys.exit(1)
def arg(k, d=None): return sys.argv[sys.argv.index(k) + 1] if k in sys.argv[:-1] else d
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def look(p):
    """Read-only: volume name, root files, El Torito boot record. Every size is bounded; nothing on the disc is run."""
    size = os.path.getsize(p); out = {"volume": "", "boot": False, "root": []}
    with open(p, "rb") as f:
        for n in range(16, 48):
            f.seek(n * SEC); b = f.read(SEC)
            if len(b) < SEC or b[1:6] != b"CD001": break
            if b[0] == 0 and b[7:30] == b"EL TORITO SPECIFICATION": out["boot"] = True
            if b[0] == 1:
                out["volume"] = "".join(c if c.isalnum() or c in "_- " else "?" for c in b[40:72].replace(b"\0", b" ").decode("ascii", "replace")).strip()
                ext, ln = struct.unpack_from("<I4xI", b, 158)
                if ext * SEC >= size or ln > 1 << 20: continue
                here = f.tell(); f.seek(ext * SEC); d = f.read(ln); f.seek(here); i = 0
                while i < len(d) and len(out["root"]) < 2000:
                    L = d[i]
                    if L == 0: i = (i // SEC + 1) * SEC; continue
                    if L < 34 or i + L > len(d): break
                    nl = d[i + 32]; nm = d[i + 33:i + 33 + nl].decode("ascii", "replace").split(";")[0].rstrip(".")
                    if nm not in ("\0", "\1", ""): out["root"].append(("".join(c if 32 < ord(c) < 127 else "?" for c in nm), bool(d[i + 25] & 2), struct.unpack_from("<I", d, i + 2)[0], struct.unpack_from("<I", d, i + 10)[0]))
                    i += L
            if b[0] == 255: break
        if not out["volume"] and not out["root"]: die("LOAD ERROR  not an ISO9660 disc image (a .bin/.cue, .mdf or .chd needs converting first)")
        pe = []
        for nm, isd, e, ln in out["root"]:
            if not isd and nm.upper().endswith(".EXE") and ln > 64 and e * SEC + 64 < size:
                f.seek(e * SEC); h = f.read(64)
                if h[:2] == b"MZ":
                    o = struct.unpack_from("<I", h, 60)[0]
                    if 0 < o < ln - 2: f.seek(e * SEC + o); pe += [nm] if f.read(2) in (b"PE", b"NE") else []
    names = {n.upper() for n, *_ in out["root"]}; out["dos"] = [n for n, isd, *_ in out["root"] if not isd and EXE.fullmatch(n) and n not in pe]
    out["kind"] = "windows" if pe or "AUTORUN.INF" in names else "dos" if out["dos"] else "boot" if out["boot"] else "data"; return out
def meta(n):
    if not NAME.fullmatch(n or ""): die("LOAD ERROR  bad name")
    try: m = json.load(open(f"{CD}/{n}.DEKCDRW_"))
    except (OSError, ValueError): die("FILE NOT FOUND")
    if not (isinstance(m, dict) and isinstance(m.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", m["sha256"]) and isinstance(m.get("path"), str)): die("LOAD ERROR  bad deck")
    return m
def mem_free(): return int(re.search(r"MemAvailable:\s+(\d+)", open("/proc/meminfo").read()).group(1)) * 1024
def add(src):
    if not os.path.isfile(src) or os.path.islink(src): die("FILE NOT FOUND")
    info = look(src); n = arg("--name") or re.sub(r"[^A-Za-z0-9_-]", "_", os.path.splitext(os.path.basename(src))[0])[:32]
    if not NAME.fullmatch(n): die("LOAD ERROR  bad name")
    to = os.path.abspath(arg("--to", CD)); os.makedirs(to, exist_ok=True); os.makedirs(CD, exist_ok=True); dst = f"{to}/{n}.iso"; sz = os.path.getsize(src)
    if os.path.exists(f"{CD}/{n}.DEKCDRW_"): die("FILE EXISTS  pick another --name")
    if os.path.abspath(src) != dst:
        if os.path.exists(dst): die("FILE EXISTS")
        if shutil.disk_usage(to).free < sz + (64 << 20): die(f"DISK FULL  {sz >> 20} MB needed in {to}; use --to for a second drive")
        shutil.copyfile(src, dst)
    h = sha(dst)
    if h != sha(src): os.unlink(dst); die("VERIFY ERROR  the copy differs")
    exe = arg("--exe") or (info["dos"][0] if len(info["dos"]) == 1 else "")
    if exe and not EXE.fullmatch(exe): die("LOAD ERROR  --exe is a plain DOS name in the disc's root")
    json.dump(dict(dek=1, kind="cdrw", name=n, sha256=h, bytes=sz, path=dst, volume=info["volume"], disc=info["kind"], exe=exe.upper()), open(f"{CD}/{n}.DEKCDRW_", "w"), indent=1)
    print(f"SAVED {n}: {info['kind']} disc '{info['volume']}', {sz >> 20} MB, {h[:12]}, start {exe or '-- pick with --exe: ' + ' '.join(info['dos'][:8])}\nREADY.")
def run(n):
    m = meta(n)
    if m["disc"] != "dos": die({"windows": "DEVICE NOT PRESENT  Windows disc: the Wine deck is not built yet", "boot": "DEVICE NOT PRESENT  bootable disc: the QEMU deck is not built yet"}.get(m["disc"], "NO PROGRAM  data disc"))
    exe = (arg("--exe") or m.get("exe") or "").upper(); mode = arg("--mode", "fsr1"); fr = arg("--from", "auto"); secs = int(arg("--seconds", "86400"))
    if not EXE.fullmatch(exe): die("WHICH PROGRAM  use --exe: " + " ".join(look(m["path"])["dos"][:12]))
    if mode not in ("fsr1", "aug"): die("SYNTAX ERROR  --mode fsr1 or aug")
    if not os.path.isfile(m["path"]): die("DISK NOT FOUND  is the second drive plugged in?")
    if os.geteuid(): die("NOT OWNER  run with doas")
    R = f"{RUN}/{n}"; subprocess.run(["umount", f"{R}/game"], stderr=subprocess.DEVNULL); subprocess.run(["umount", f"{R}/cd"], stderr=subprocess.DEVNULL); shutil.rmtree(R, ignore_errors=True)
    for d in ("cd", "game", "conf"): os.makedirs(f"{R}/{d}")
    iso, room = m["path"], mem_free() - m["bytes"] > (1536 << 20)
    if fr == "ram" and not room: die("OUT OF MEMORY  this disc does not fit in RAM, use --from stick")
    if fr == "ram" or (fr == "auto" and room): iso = f"{R}/disc.iso"; shutil.copyfile(m["path"], iso); fr = "ram"
    else: fr = "stick"
    if sha(iso) != m["sha256"]: shutil.rmtree(R); die("VERIFY ERROR  the disc changed since it was added")
    mods = sorted(x for x in (os.listdir(f"{MODZ}/{n}") if os.path.isdir(f"{MODZ}/{n}") else []) if NAME.fullmatch(x) and os.path.isdir(f"{MODZ}/{n}/{x}") and not os.path.islink(f"{MODZ}/{n}/{x}"))
    sv = f"{SAVES}/{n}"; os.makedirs(f"{sv}/up", exist_ok=True); os.makedirs(f"{sv}/work", exist_ok=True)
    W, H = map(int, open("/sys/class/graphics/fb0/virtual_size").read().split(",")); H = min(H, W * 3 // 4, 960); W = H * 4 // 3 // 2 * 2
    try:
        subprocess.run(["mount", "-t", "iso9660", "-o", "loop,ro,nosuid,nodev,noexec", iso, f"{R}/cd"], check=True)
        low = ":".join([f"{MODZ}/{n}/{x}" for x in reversed(mods)] + [f"{R}/cd"])
        subprocess.run(["mount", "-t", "overlay", "-o", f"lowerdir={low},upperdir={sv}/up,workdir={sv}/work,nosuid,nodev,noexec", "overlay", f"{R}/game"], check=True)
        open(f"{R}/conf/game.conf", "w").write("[cpu]\ncycles=auto\n[autoexec]\n@echo off\nmount c /game\nimgmount d /disc.iso -t iso\nc:\n" + f"call {exe}\n")
        print(f"LOAD \"{n}\",8,1  from {fr}, mods: {' '.join(mods) or 'none'}, {exe}, {W}x{H}", flush=True)
        env = dict(VK_DRIVER_FILES="/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json", LD_LIBRARY_PATH="/k", SPV="/k/spv", XDG_RUNTIME_DIR="/tmp", HOME="/tmp", FONT="/k/font8x8.bin", EMUSYS="/tmp", TITLE=n.upper(), CANVAS="640x400", WARM="1", ESCHOLD="1", UP="1", EMUOPT="dosbox_use_options=false", MESA_SHADER_CACHE_DIR="/tmp")
        if mode == "aug": env["AUG"] = "1"; env["CANVAS"] = "320x200"
        c = ["docker", "run", "--rm", "--init", "--name", f"dekcd_{n}", "--network", "none", "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--pids-limit", "256", "--memory", "3g"]
        for g in ("input", "video", "audio"): c += ["--group-add", next(l.split(":")[2] for l in open("/etc/group") if l.startswith(g + ":"))]
        for d in ["/dev/fb0"] + [f"/dev/dri/{x}" for x in sorted(os.listdir("/dev/dri")) if x.startswith("renderD")] + (["/dev/snd"] if os.path.isdir("/dev/snd") else []) + [f"/dev/input/{x}" for x in sorted(os.listdir("/dev/input")) if x.startswith("event")]: c += ["--device", d]
        for h, g, o in (("/usr", "/usr", "ro"), ("/lib", "/lib", "ro"), (K, "/k", "ro"), (f"{R}/conf", "/conf", "ro"), (iso, "/disc.iso", "ro"), (f"{R}/game", "/game", "rw")): c += ["-v", f"{h}:{g}:{o}"]
        for k, v in env.items(): c += ["-e", f"{k}={v}"]
        if os.path.exists(f"{MU}/mu_unmute.sh"): subprocess.run(["sh", f"{MU}/mu_unmute.sh"])
        r = subprocess.run(c + ["alpine:latest", "/k/fsrvk", "NVK", "/tmp", "play", "/k/doom/dosbox_libretro.so", "/conf/game.conf", str(W), str(H), str(secs)], capture_output=True, text=True)
        got = [l for l in (r.stdout + r.stderr).splitlines() if l.startswith("PLAY|")]; print(got[-1] if got else "?PLAYER  " + (r.stdout + r.stderr)[-400:]); open(f"{CD}/.last", "w").write(n)
    except subprocess.CalledProcessError as e: print("?MOUNT", " ".join(map(str, e.cmd))[:120])
    finally:
        subprocess.run(["docker", "rm", "-f", f"dekcd_{n}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for d in ("game", "cd"): subprocess.run(["umount", f"{R}/{d}"], stderr=subprocess.DEVNULL)
        if not any(R in l for l in open("/proc/mounts")): shutil.rmtree(R, ignore_errors=True)
        os.system("chvt 2 2>/dev/null; chvt 1 2>/dev/null")
    print("READY.")
if __name__ == "__main__":
    a = sys.argv[1].upper() if len(sys.argv) > 1 else ""; p = sys.argv[2] if len(sys.argv) > 2 else ""
    if a == "ADD" and p: add(p)
    elif a == "LIST":
        for f in sorted(os.listdir(CD)) if os.path.isdir(CD) else []:
            if f.endswith(".DEKCDRW_"): m = meta(f[:-9]); print(f"{m['name']:<32} {m['disc']:<8} {m['bytes'] >> 20:>5} MB  {m.get('exe') or '--'}  {'ON DISK' if os.path.isfile(m['path']) else '?DISK NOT FOUND'}")
        print("READY.")
    elif a == "INFO" and p: i = look(meta(p)["path"]); print(i["kind"], i["volume"], "bootable" if i["boot"] else "", "DOS programs:", *i["dos"][:20]); print("READY.")
    elif a == "RUN" and p == "--last":
        try: run(open(f"{CD}/.last").read().strip())
        except OSError: die("FILE NOT FOUND  nothing has run yet")
    elif a == "RUN" and p: run(p)
    else: print(__doc__)
