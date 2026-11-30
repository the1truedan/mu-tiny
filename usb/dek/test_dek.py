import copy, glob, json, os, sys
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(__file__)); import dek
H = "a" * 64; n = 0
base = dict(dek=1, kind="floppy", name="X", version="1", license="MIT", cite="me", pull=[dict(url="https://a.b/c", sha256=H, bytes=1)])
def t(label, ext, want_ok, **kw):
  global n; d = copy.deepcopy(base); d.update(kw); d = {k: v for k, v in d.items() if v is not None}
  _, bad = dek.check("f." + ext, json.dumps(d).encode()); assert (not bad) == want_ok, (label, bad); n += 1
t("good", "DEKFLP_", True); t("wrong kind", "DEKCAS_", False); t("unknown ext", "EXE", False); t("no underscore", "DEKFLP", False); t("dash", "DEKFLP-", False); t("two underscores", "DEKFLP__", False); t("DOS installer file", "EX_", False); t("bare .DEK (Magic Online uses it)", "DEK", False, kind="deck", pull=None, members=[dict(file="A.DEKFLP_", sha256=H)])
for e, k in (("DEKCAS_", "cassette"), ("DEKmTAP_", "minitape"), ("DEKMTAP_", "minitape"), ("DEKPLT_", "platter")): t(e, e, True, kind=k)
P = lambda **k: [dict(dict(url="https://a.b/c", sha256=H, bytes=1), **k)]
for l, p in (("no hash", P(sha256=None)), ("short hash", P(sha256="a" * 63)), ("login in url", P(url="https://u:p@a.b/c")), ("signed query", P(url="https://a.b/c?token=x")),
  ("file url", P(url="file:///etc/shadow")), ("javascript", P(url="javascript:1")), ("magnet", P(url="magnet:?xt=urn:btih:x")), ("path out", P(**{"as": "../x"})), ("escape in url", P(url="https://a.b/\x1b[2J")),
  ("extra key", P(cmd="rm")), ("bytes bool", P(bytes=True)), ("empty", [])): t(l, "DEKFLP_", False, pull=p)
for s in ("http", "ftp", "sftp", "s3", "b2", "oci"): t(s, "DEKFLP_", True, pull=P(url=s + "://a.b/c"))
for l, kw in (("escape in title", dict(name="\x1b[31mX")), ("bidi title", dict(name="a‮b")), ("shell run", dict(run="sh -c id")), ("unknown key", dict(post_install="x")), ("bad gpu", dict(needs=dict(gpu_path=["rm"]))), ("unhashable gpu", dict(needs=dict(gpu_path=[[]]))),
  ("version 2", dict(dek=2)), ("dek true", dict(dek=True)), ("device on floppy", dict(device=dict(by_id="usb-abcd", mode="ro", jail="vm"))), ("no license", dict(license=None)), ("no cite", dict(cite=None)), ("members on floppy", dict(members=[])),): t(l, "DEKFLP_", False, **kw)
D = lambda **k: dict(dict(by_id="usb-ACME_1234-0:0", mode="ro", jail="vm"), **k)
t("drive", "DEKHDD_", True, kind="drive", pull=None, device=D()); t("drive ask", "DEKHDD_", True, kind="drive", pull=None, device=D(mode="ask-rw"))
for l, v in (("sda", D(by_id="/dev/sda")), ("glob", D(by_id="usb-*")), ("dotdot", D(by_id="usb-../../sda")), ("newline", D(by_id="usb-abcd\n")), ("rw", D(mode="rw")), ("no jail", D(jail="host")), ("none", None)): t(l, "DEKHDD_", False, kind="drive", pull=None, device=v)
M = lambda f: [dict(file=f, sha256=H)]
t("deck", "DEKSET_", True, kind="deck", pull=None, members=M("A.DEKFLP_"))
for f in ("../A.DEKFLP_", "B.DEKSET_", "B.DEK", "x.sh", "A.DEKFLP_\n"): t("member " + f, "DEKSET_", False, kind="deck", pull=None, members=M(f))
for l, r in (("dup key", b'{"dek":1,"dek":1}'), ("list", b"[]"), ("not json", b"x"), ("not utf8", b"\xff"), ("big", b" " * (dek.MAX + 1)), ("deep", b"[" * 200000)):
  _, bad = dek.check("f.DEKFLP_", r); assert bad, l; n += 1
node = dict(gpu_path=["cpu", "cl-nouveau"], ram_mb=7800, arch="x86_64", kvm=False)
for need, ok in ((dict(gpu_path=["cuda"]), 0), (dict(gpu_path=["cuda", "cl-nouveau"]), 1), (dict(kvm=True), 0), (dict(ram_mb=8000), 0), (dict(arch="aarch64"), 0), ({}, 1)):
  assert (not dek.fits(dict(needs=need), node)) == bool(ok), need; n += 1
for f in sorted(glob.glob(os.path.join(os.path.dirname(__file__), "examples", "*"))):
  bad, _ = dek.load(f); assert not bad, (f, bad); n += 1
import hashlib, subprocess, tempfile
def ok(x, label):
  global n; assert x, label; n += 1
with tempfile.TemporaryDirectory() as td:
  W = lambda f, o: open(os.path.join(td, f), "w").write(o if isinstance(o, str) else json.dumps(o))
  fl = dict(base, needs=dict(gpu_path=["cuda"])); W("A.DEKFLP_", fl)
  S = lambda f, h: dict(dek=1, kind="deck", name="S", version="1", license="MIT", cite="me", members=[dict(file=f, sha256=h)])
  h = hashlib.sha256(open(os.path.join(td, "A.DEKFLP_"), "rb").read()).hexdigest(); sp = os.path.join(td, "S.DEKSET_")
  W("S.DEKSET_", S("A.DEKFLP_", h)); b, w = dek.load(sp, node); ok(not b and w, "set reports a member the node cannot run")
  b, w = dek.load(sp, dict(node, gpu_path=["cuda"])); ok(not b and not w, "set ok on the right node")
  W("A.DEKFLP_", json.dumps(fl) + " "); ok(dek.load(sp, node)[0], "one changed byte is refused")
  W("S.DEKSET_", S("B.DEKFLP_", h)); ok(dek.load(sp, node)[0], "missing member")
  os.symlink("/etc/hosts", os.path.join(td, "L.DEKFLP_")); W("S.DEKSET_", S("L.DEKFLP_", h)); ok("cannot read" in dek.load(sp, node)[0][0], "symlink member")
  os.mkfifo(os.path.join(td, "P.DEKFLP_")); ok(dek.load(os.path.join(td, "P.DEKFLP_"))[0], "pipe does not hang")
  W("M.DEKSET_", "<?xml version='1.0'?><Deck/>"); ok(dek.load(os.path.join(td, "M.DEKSET_"))[0], "a Magic deck is refused")
  open(os.path.join(td, "E\x1b[2J.DEKFLP_"), "w").write("x")
  run = lambda *a: subprocess.run([sys.executable, "-B", dek.__file__, *a], capture_output=True, text=True)
  r = run("LIST", td, "--node", json.dumps(node)); ok(r.returncode == 0 and "\x1b" not in r.stdout and r.stdout.endswith("READY.\n"), "list prints harmless")
  ok(run().stdout.endswith("READY.\n"), "no command still prints READY"); ok(run("RUN", "x").returncode == 1, "RUN not built"); ok(run("LIST", "/nope").returncode == 1, "no folder")
  ok(run("CHECK", sp, "--node", "x").returncode == 1, "bad node")
print(n, "checks OK")
