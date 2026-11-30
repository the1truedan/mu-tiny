#!/usr/bin/env python3
"""dek.py: check a M.U.T.I.N.Y. deck file: .DEKFLP_ .DEKCAS_ .DEKmTAP_ .DEKPLT_ .DEKHDD_, or a .DEKSET_ of them (JSON). It only reads and reports: no download, no mount, no run.
  dek LIST [FOLDER] | dek CHECK FILE [--node '{"gpu_path":["cl-nouveau"],"ram_mb":7800,"arch":"x86_64","kvm":false}']
Exit 0 = loadable here, 1 = refused (bad deck), 2 = good deck, wrong node (?DISK NOT FOUND)."""
import hashlib, json, os, re, stat, sys
from urllib.parse import urlsplit
# The trailing underscore is a nod to the DOS installer disks (SETUP.EX_): there it meant "expand me", here it underscores the next process.
KINDS = {"dekset_": "deck", "dekflp_": "floppy", "dekcas_": "cassette", "dekmtap_": "minitape", "dekplt_": "platter", "dekhdd_": "drive"}
PATHS = {"cpu", "cl-nouveau", "cl-amd", "nv-nak", "cuda"}
SCHEMES = {"https", "http", "ftp", "sftp", "s3", "b2", "oci"}
TOP = {"dek", "kind", "name", "version", "license", "source_code", "cite", "pull", "needs", "run", "device", "members", "note"}
MAX = 1 << 20
def safe(s):   # titles are hostile: no control characters, no bidi tricks, no non-ASCII (the menu prints a plain 40-column screen)
  return isinstance(s, str) and 0 < len(s) <= 200 and all(32 <= ord(c) < 127 for c in s)
def _nodup(pairs):
  d = {}
  for k, v in pairs:
    if k in d: raise ValueError(f"key given twice: {k!r}")
    d[k] = v
  return d
def check(path, raw):
  bad = []
  ext = path.rsplit(".", 1)[-1].lower() if "." in path else ""   # FAT sticks ignore case, so .DEKmTAP and .DEKMTAP are one kind
  if ext not in KINDS: return None, [f"unknown extension .{ext}"]
  if len(raw) > MAX: return None, ["deck file over 1 MiB"]
  try: d = json.loads(raw.decode("utf-8"), object_pairs_hook=_nodup)
  except (ValueError, RecursionError) as e: return None, [f"not valid JSON: {str(e)[:80]}"]
  if not isinstance(d, dict): return None, ["top level is not an object"]
  for k in d:
    if k not in TOP: bad.append(f"unknown key {k!r:.40}")
  if type(d.get("dek")) is not int or d["dek"] != 1: bad.append("dek must be 1")
  if d.get("kind") != KINDS[ext]: bad.append(f"extension .{ext} means kind {KINDS[ext]!r}")
  for k in ("name", "version", "license", "cite"):
    if not safe(d.get(k)): bad.append(f"{k}: plain ASCII text, 1 to 200 characters, required")
  for k in ("source_code", "note"):
    if k in d and not safe(d[k]): bad.append(f"{k}: plain ASCII text")
  if "run" in d and d["run"] not in ("oci", "qemu", "emulator", "view"): bad.append("run is one of oci, qemu, emulator, view (never a shell command)")
  pulls = d.get("pull", [])
  if not isinstance(pulls, list) or len(pulls) > 64: bad.append("pull must be a list of at most 64"); pulls = []
  if KINDS[ext] in ("floppy", "cassette", "minitape", "platter") and not pulls: bad.append("nothing to pull")
  for i, p in enumerate(pulls):
    if not isinstance(p, dict) or set(p) - {"url", "sha256", "bytes", "as"}: bad.append(f"pull {i}: only url, sha256, bytes, as"); continue
    try: u = urlsplit(p["url"]); u.port
    except (KeyError, ValueError, TypeError, AttributeError): bad.append(f"pull {i}: bad url"); continue
    if not safe(p["url"]) or " " in p["url"] or u.scheme not in SCHEMES or not u.hostname: bad.append(f"pull {i}: url scheme or host not allowed")
    elif "@" in u.netloc or u.query: bad.append(f"pull {i}: no login or ?query in a url (keys come from the owner at run time)")
    if not isinstance(p.get("sha256"), str) or not re.fullmatch(r"[0-9a-f]{64}", p["sha256"]): bad.append(f"pull {i}: no SHA-256, no load")
    if type(p.get("bytes")) is not int or p["bytes"] <= 0: bad.append(f"pull {i}: bytes must be a positive integer")
    if "as" in p and not (isinstance(p["as"], str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", p["as"])): bad.append(f"pull {i}: bad file name")
  n = d.get("needs", {})
  if not isinstance(n, dict) or set(n) - {"gpu_path", "ram_mb", "arch", "kvm", "driver"}: bad.append("needs: only gpu_path, ram_mb, arch, kvm, driver")
  else:
    g = n.get("gpu_path", [])
    if not isinstance(g, list) or any(not isinstance(x, str) or x not in PATHS for x in g): bad.append("gpu_path: list from " + ", ".join(sorted(PATHS)))
    if "ram_mb" in n and (type(n["ram_mb"]) is not int or n["ram_mb"] <= 0): bad.append("ram_mb must be a positive integer")
    if "kvm" in n and type(n["kvm"]) is not bool: bad.append("kvm must be true or false")
    for k in ("arch", "driver"):
      if k in n and not safe(n[k]): bad.append(f"{k}: plain ASCII text")
  dev = d.get("device")
  if KINDS[ext] == "drive":
    # a whole device goes to one jail: name one exact device, read-only unless the owner confirms on the node itself
    if not isinstance(dev, dict) or set(dev) - {"by_id", "mode", "jail"}: bad.append("drive needs device {by_id, mode, jail}")
    else:
      if not (isinstance(dev.get("by_id"), str) and re.fullmatch(r"(usb|ata|nvme|pci)-[A-Za-z0-9][A-Za-z0-9._:-]{3,120}", dev["by_id"])): bad.append("device.by_id: one exact usb-/ata-/nvme-/pci- id, never /dev/sdX or a wildcard")
      if dev.get("mode") not in ("ro", "ask-rw"): bad.append("device.mode: ro, or ask-rw (owner confirms on the node each time)")
      if dev.get("jail") not in ("vm", "container"): bad.append("device.jail: vm or container")
  elif dev is not None: bad.append("only .DEKHDD_ may name a device")
  mem = d.get("members")
  if KINDS[ext] == "deck":
    if not isinstance(mem, list) or not 0 < len(mem) <= 64 or any(not isinstance(m, dict) or set(m) != {"file", "sha256"} or not isinstance(m["file"], str) or
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\.(?i:DEKFLP_|DEKCAS_|DEKMTAP_|DEKPLT_|DEKHDD_)", m["file"]) or
        not isinstance(m["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", m["sha256"]) for m in mem):
      bad.append("a .DEKSET_ lists members [{file, sha256}] beside it: media decks only, no paths, no set inside a set")
  elif mem is not None: bad.append("only .DEKSET_ may have members")
  return d, bad
def fits(d, node):
  n, why = d.get("needs", {}), []
  if n.get("gpu_path") and not set(n["gpu_path"]) & set(node.get("gpu_path", [])): why.append("needs " + " or ".join(n["gpu_path"]))
  if n.get("ram_mb", 0) > node.get("ram_mb", 0): why.append(f"needs {n['ram_mb']} MB RAM")
  if n.get("arch") and n["arch"] != node.get("arch"): why.append("needs " + n["arch"])
  if n.get("kvm") and not node.get("kvm"): why.append("needs KVM")
  return why
def read(path):   # regular file only, no symlink, opened once
  fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
  with os.fdopen(fd, "rb") as f:
    if not stat.S_ISREG(os.fstat(fd).st_mode): raise OSError("not a regular file")
    return f.read(MAX + 1)
def load(path, node=None):
  """(bad, why): everything wrong with the deck (and, for a set, every member), then everything this node lacks."""
  try: raw = read(path)
  except OSError as e: return [f"cannot read: {e.strerror or e}"], []
  d, bad = check(path, raw)
  if bad: return bad, []
  why = fits(d, node) if node is not None else []
  for m in d.get("members", []):
    q = os.path.join(os.path.dirname(os.path.abspath(path)), m["file"])
    try: mraw = read(q)
    except OSError as e: bad.append(f"{m['file']}: cannot read: {e.strerror or e}"); continue
    if hashlib.sha256(mraw).hexdigest() != m["sha256"]: bad.append(f"{m['file']}: SHA-256 does not match the set"); continue
    md, mbad = check(m["file"], mraw)
    bad += [f"{m['file']}: {b}" for b in mbad]
    if not mbad and node is not None: why += [f"{m['file']}: {w}" for w in fits(md, node)]
  return bad, why
def show(s): return "".join(c if 32 <= ord(c) < 127 else "?" for c in s)
def listing(folder, node):
  for f in sorted(os.listdir(folder)):
    if f.rsplit(".", 1)[-1].lower() not in KINDS or "." not in f: continue
    bad, why = load(os.path.join(folder, f), node)
    print(f"{show(f)[:28]:28} " + ("?LOAD ERROR" if bad else "?DISK NOT FOUND" if why else "OK"))
def main(a):
  node = None
  if "--node" in a:
    i = a.index("--node")
    try: node = json.loads(a[i + 1]); assert isinstance(node, dict)
    except (IndexError, ValueError, AssertionError): print("?NODE ERROR"); return 1
    a = a[:i] + a[i + 2:]
  cmd = a[0].upper() if a else ""
  if cmd == "LIST" and len(a) <= 2:
    try: listing(a[1] if len(a) == 2 else ".", node)
    except OSError as e: print("?LOAD ERROR\n  " + show(str(e))); return 1
    print("READY."); return 0
  if cmd != "CHECK" or len(a) != 2: print("DEK = DECK\n  LIST [FOLDER]\n  CHECK FILE\n  (LOAD, RUN, EJECT: not built)\nREADY."); return 1
  bad, why = load(a[1], node)
  if bad: print("?LOAD ERROR"); [print("  " + show(b)) for b in bad]; return 1
  if why: print("?DISK NOT FOUND"); [print("  " + show(w)) for w in why]; return 2
  print("OK" if node is not None else "OK (file only, node not checked)"); print("READY."); return 0
if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
