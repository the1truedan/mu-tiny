import json, os, struct, subprocess, sys, tempfile
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); n = 0
def iso(root, boot=False, vol=b"TEST"):
    d = b""
    for nm, data in root: d += bytes([33 + len(nm) + (1 - len(nm) % 2), 0]) + struct.pack("<I", 30) + struct.pack(">I", 30) + struct.pack("<I", len(data)) + struct.pack(">I", len(data)) + b"\0" * 7 + b"\0" + b"\0" * 6 + bytes([len(nm)]) + nm + (b"\0" if len(nm) % 2 == 0 else b"")
    v = bytearray(2048); v[0] = 1; v[1:6] = b"CD001"; v[40:72] = vol.ljust(32); struct.pack_into("<I", v, 158, 25); struct.pack_into("<I", v, 166, 2048)
    e = bytearray(2048); e[0] = 0; e[1:6] = b"CD001"; e[7:30] = b"EL TORITO SPECIFICATION"; t = bytearray(2048); t[0] = 255; t[1:6] = b"CD001"
    b = bytearray(2048 * 32); b[16 * 2048:17 * 2048] = v; i = 17
    if boot: b[i * 2048:(i + 1) * 2048] = e; i += 1
    b[i * 2048:(i + 1) * 2048] = t; b[25 * 2048:25 * 2048 + len(d)] = d; dat = root[0][1] if root else b""; b[30 * 2048:30 * 2048 + len(dat)] = dat; return bytes(b)
with tempfile.TemporaryDirectory() as T:
    os.makedirs(T + "/mu/cd"); P = T + "/mu/cd/dekcd.py"; open(P, "w").write(open(H + "/dekcd.py").read())
    def go(*a): return subprocess.run([sys.executable, "-B", P, *a], capture_output=True, text=True, timeout=30)
    def add(nm, data, *a): open(f"{T}/{nm}.iso", "wb").write(data); return go("ADD", f"{T}/{nm}.iso", *a)
    def ok(x, l):
        global n; assert x, l; n += 1
    pe = bytearray(256); pe[:2] = b"MZ"; pe[60:64] = struct.pack("<I", 128); pe[128:130] = b"PE"
    r = add("dos", iso([(b"GAME.COM;1", b"\xc3" * 64)])); ok("dos disc" in r.stdout and "start GAME.COM" in r.stdout, "dos " + r.stdout + r.stderr)
    r = add("win", iso([(b"SETUP.EXE;1", bytes(pe))])); ok("windows disc" in r.stdout, "pe " + r.stdout)
    r = add("boot", iso([(b"A.TXT;1", b"x")], boot=True)); ok("boot disc" in r.stdout, "boot")
    r = add("data", iso([(b"A.TXT;1", b"x")])); ok("data disc" in r.stdout, "data")
    r = add("junk", os.urandom(70000)); ok(r.returncode == 1 and "LOAD ERROR" in r.stdout, "junk")
    r = add("empty", b""); ok(r.returncode == 1 and "Traceback" not in r.stderr, "empty")
    r = add("esc", iso([(b"A\x1b[2J.EXE", b"x")], vol=b"\x1b[31mX")); ok("\x1b" not in r.stdout, "escape codes stay out")
    r = add("evil", iso([(b"A.BAT;1", b"x")]), "--exe", "A.BAT\nrm"); ok(r.returncode == 1, "newline in exe")
    r = add("path", iso([(b"A.BAT;1", b"x")]), "--exe", "..\\A.BAT"); ok(r.returncode == 1, "path in exe")
    r = add("nm", iso([(b"A.BAT;1", b"x")]), "--name", "../x"); ok(r.returncode == 1, "path in name")
    ok(add("dos", iso([(b"GAME.COM;1", b"\xc3" * 64)])).returncode == 1, "no silent overwrite")
    b = bytearray(iso([(b"A.COM;1", b"x")])); struct.pack_into("<I", b, 16 * 2048 + 158, 0xFFFFFFFF); r = add("far", bytes(b)); ok("Traceback" not in r.stderr, "root past the end")
    b = bytearray(iso([(b"A.COM;1", b"x")])); struct.pack_into("<I", b, 16 * 2048 + 166, 0xFFFFFFFF); r = add("huge", bytes(b)); ok("Traceback" not in r.stderr, "huge root")
    b = bytearray(iso([(b"A.COM;1", b"x")])); b[25 * 2048 + 32] = 255; r = add("name", bytes(b)); ok("Traceback" not in r.stderr, "name past the record")
    os.symlink(f"{T}/dos.iso", f"{T}/ln.iso"); ok(go("ADD", f"{T}/ln.iso").returncode == 1, "symlink")
    ok("DEVICE NOT PRESENT" in go("RUN", "win").stdout, "windows refused"); ok("DEVICE NOT PRESENT" in go("RUN", "boot").stdout, "bootable refused"); ok("NO PROGRAM" in go("RUN", "data").stdout, "data refused")
    ok(go("RUN", "../dos").returncode == 1, "run path"); ok("ON DISK" in go("LIST").stdout, "list"); os.unlink(T + "/mu/dek/cd/dos.iso"); ok("DISK NOT FOUND" in go("LIST").stdout, "missing disc")
print(n, "checks OK")
