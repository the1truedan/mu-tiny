#!/usr/bin/env python3
"""μ-tiny-dual-ity: build an OpenCore + macOS recovery side onto a μ-tiny stick (Dan 12/13).

Ships no Apple or prebuilt EFI bits: every piece is fetched on the owner's machine (OpenCore and kexts from their
GitHub releases, the recovery image from Apple through OpenCorePkg's macrecovery.py). Stdlib only.

  duality.py probe                      board, CPU flags, disks, free space
  duality.py fetch   [--work DIR]       releases + recovery into DIR (default /media/mustore/duality)
  duality.py efi     [--work DIR]       assemble EFI/OC + config.plist, run ocvalidate
  duality.py write   --esp MNT --rec MNT [--yes]   copy EFI/OC to the stick's FAT partition and the recovery to an ext4 one
  duality.py bootentry --disk DEV --part N [--yes]   add a firmware boot entry (not put first in BootOrder)
Without --yes, write and bootentry only print what they would do.
"""
import argparse, glob, hashlib, json, os, plistlib, re, shutil, subprocess, sys, time, urllib.request, uuid, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "mu-tiny-duality"}


def log(work, msg):
    line = time.strftime("%F %T ") + msg
    print(line, flush=True)
    if work:
        os.makedirs(work, exist_ok=True)
        with open(os.path.join(work, "duality.log"), "a") as f:
            f.write(line + "\n")


def rd(p, d=""):
    try:
        return open(p).read().strip()
    except OSError:
        return d


def free_gb(path):
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize / 1e9


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_board(name=None):
    prod = name or rd("/sys/class/dmi/id/product_name")
    for p in glob.glob(os.path.join(HERE, "boards", "*.json")):
        b = json.load(open(p))
        if b.get("dmi_product") == prod:
            return b
    sys.exit(f"duality: no board template for '{prod}' in {HERE}/boards")


def get(url, dest=None):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r:
        if dest is None:
            return r.read()
        tmp = dest + ".part"
        with open(tmp, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        os.replace(tmp, dest)
        return dest


# ---------------------------------------------------------------- probe
def cmd_probe(a):
    flags = set()
    for line in rd("/proc/cpuinfo").splitlines():
        if line.startswith("flags"):
            flags = set(line.split(":", 1)[1].split())
            break
    print("board:", rd("/sys/class/dmi/id/sys_vendor"), rd("/sys/class/dmi/id/product_name"),
          "| fw:", rd("/sys/class/dmi/id/bios_version"), "| uefi:", os.path.isdir("/sys/firmware/efi"))
    print("cpu flags:", " ".join(f"{f}={'yes' if f in flags else 'no'}" for f in
                                 ("sse4_2", "avx", "avx2", "fma", "vmx", "constant_tsc", "nonstop_tsc")))
    for b in sorted(glob.glob("/sys/block/sd*") + glob.glob("/sys/block/nvme*") + glob.glob("/sys/block/mmcblk*")):
        size = int(rd(b + "/size", "0")) * 512 / 1e9
        usb = "usb" if "/usb" in os.path.realpath(b) else "int"
        print(f"disk {os.path.basename(b)}: {size:.1f} GB {usb} model={rd(b + '/device/model')}")
    for line in rd("/proc/mounts").splitlines():
        dev, mnt, fs = line.split()[:3]
        if dev.startswith("/dev/") and not dev.startswith("/dev/loop"):
            print(f"mount {dev} {mnt} {fs} free={free_gb(mnt):.2f} GB")
    b = load_board(a.board)
    print("template:", b["dmi_product"], "->", b["macos"]["name"], b["smbios"])


# ---------------------------------------------------------------- fetch
def latest_asset(repo, pattern):
    rel = json.loads(get(f"https://api.github.com/repos/{repo}/releases/latest"))
    for asset in rel.get("assets", []):
        if re.search(pattern, asset["name"]):
            return rel["tag_name"], asset["name"], asset["browser_download_url"], asset.get("size", 0)
    # itlwm marks some builds pre-release: fall back to the newest release with a matching asset
    for rel in json.loads(get(f"https://api.github.com/repos/{repo}/releases?per_page=15")):
        for asset in rel.get("assets", []):
            if re.search(pattern, asset["name"]):
                return rel["tag_name"], asset["name"], asset["browser_download_url"], asset.get("size", 0)
    raise RuntimeError(f"{repo}: no asset matches {pattern}")


def cmd_fetch(a):
    b, w = load_board(a.board), a.work
    dl = os.path.join(w, "dl")
    os.makedirs(dl, exist_ok=True)
    log(w, f"fetch: work={w} free={free_gb(w):.1f} GB (needs about 1 GB: recovery ~0.7 GB + releases ~0.1 GB)")
    if free_gb(w) < 2:
        sys.exit("duality: under 2 GB free at the work dir, stopping")
    manifest = {"board": b["dmi_product"], "fetched": time.strftime("%F %T"), "items": []}
    for r in b["releases"]:
        tag, name, url, size = latest_asset(r["repo"], r["asset"])
        dest = os.path.join(dl, name)
        if not os.path.exists(dest):
            log(w, f"fetch: {r['repo']} {tag} {name} ({size / 1e6:.1f} MB)")
            get(url, dest)
        manifest["items"].append({"repo": r["repo"], "tag": tag, "file": name, "sha256": sha256(dest)})
    for f in b["files"]:
        dest = os.path.join(dl, os.path.basename(f["to"]))
        if not os.path.exists(dest):
            try:
                get(f["url"], dest)
                log(w, f"fetch: {os.path.basename(dest)}")
            except Exception as e:
                if not f.get("optional"):
                    raise
                log(w, f"fetch: optional {os.path.basename(dest)} skipped ({e})")
                continue
        manifest["items"].append({"url": f["url"], "file": os.path.basename(dest), "sha256": sha256(dest)})
    # recovery image from Apple, through OpenCorePkg's own macrecovery.py
    oc_zip = next(os.path.join(dl, i["file"]) for i in manifest["items"] if i.get("repo") == "acidanthera/OpenCorePkg")
    oc = os.path.join(w, "oc")
    if not os.path.isdir(oc):
        zipfile.ZipFile(oc_zip).extractall(oc)
    rec = os.path.join(w, "com.apple.recovery.boot")
    os.makedirs(rec, exist_ok=True)
    if not glob.glob(os.path.join(rec, "*.dmg")):
        mr = os.path.join(oc, "Utilities", "macrecovery", "macrecovery.py")
        log(w, f"fetch: macOS {b['macos']['name']} recovery from Apple (board {b['macos']['board_id']})")
        subprocess.run([sys.executable, mr, "-b", b["macos"]["board_id"], "-m", b["macos"]["mlb"],
                        "-o", rec, "download"], check=True, cwd=os.path.dirname(mr))
    for p in sorted(glob.glob(os.path.join(rec, "*"))):
        manifest["items"].append({"apple": os.path.basename(p), "bytes": os.path.getsize(p), "sha256": sha256(p)})
        log(w, f"fetch: recovery {os.path.basename(p)} {os.path.getsize(p) / 1e6:.1f} MB")
    json.dump(manifest, open(os.path.join(w, "manifest.json"), "w"), indent=1)
    log(w, f"fetch: done, {len(manifest['items'])} items, manifest.json written")


# ---------------------------------------------------------------- efi
def find_kexts(root):
    """kext bundles in an unpacked zip, top-level ones only (plugins stay inside their parent)."""
    out = {}
    for p in glob.glob(os.path.join(root, "**", "*.kext"), recursive=True):
        rel = os.path.relpath(p, root)
        if rel.count(".kext") > 1 or "dSYM" in rel or "__MACOSX" in rel:	# plugin, debug symbols, mac zip resource forks
            continue
        if not os.path.exists(os.path.join(p, "Contents", "Info.plist")):
            continue
        name = os.path.basename(p)[:-5]
        if name in out and "debug" in rel.lower():	# zips that carry Release and Debug builds: keep Release
            continue
        out[name] = p
    return out


def kext_entries(kdir, name):
    """Kernel/Add entries for a kext and its PlugIns (parent first)."""
    ents = []
    def one(rel):
        info = plistlib.load(open(os.path.join(kdir, rel, "Contents", "Info.plist"), "rb"))
        exe = info.get("CFBundleExecutable")
        ents.append({"Arch": "x86_64", "BundlePath": rel, "Comment": os.path.basename(rel), "Enabled": True,
                     "ExecutablePath": f"Contents/MacOS/{exe}" if exe else "", "MaxKernel": "", "MinKernel": "",
                     "PlistPath": "Contents/Info.plist"})
    top = f"{name}.kext"
    one(top)
    for plug in sorted(glob.glob(os.path.join(kdir, top, "Contents", "PlugIns", "*.kext"))):
        one(os.path.relpath(plug, kdir))
    return ents


def val(v):
    return bytes.fromhex(v[4:]) if isinstance(v, str) and v.startswith("hex:") else v


def macserial(oc, model, w):
    for exe in ("macserial.linux", "macserial"):
        p = os.path.join(oc, "Utilities", "macserial", exe)
        if not os.path.exists(p):
            continue
        os.chmod(p, 0o755)
        try:
            out = subprocess.run([p, "-m", model, "-g", "-n", "1"], capture_output=True, text=True, timeout=30).stdout
            m = re.search(r"(\S+)\s*\|\s*(\S+)", out)
            if m:
                return m.group(1), m.group(2)
        except OSError as e:
            log(w, f"efi: {exe} did not run ({e})")
    return None, None


def cmd_efi(a):
    b, w = load_board(a.board), a.work
    oc, dl = os.path.join(w, "oc"), os.path.join(w, "dl")
    out = os.path.join(w, "EFI")
    if os.path.isdir(out):
        shutil.rmtree(out)
    shutil.copytree(os.path.join(oc, "X64", "EFI"), out)
    O = os.path.join(out, "OC")
    # drivers: keep only the board's list (HfsPlus comes from dl/)
    shutil.copy(os.path.join(dl, "HfsPlus.efi"), os.path.join(O, "Drivers"))
    for d in os.listdir(os.path.join(O, "Drivers")):
        if d not in b["drivers"]:
            os.remove(os.path.join(O, "Drivers", d))
    missing = [d for d in b["drivers"] if not os.path.exists(os.path.join(O, "Drivers", d))]
    if missing:
        log(w, f"efi: drivers not found: {missing}")
    # tools: keep OpenShell only
    for t in os.listdir(os.path.join(O, "Tools")):
        if t != "OpenShell.efi":
            os.remove(os.path.join(O, "Tools", t))
    # ACPI
    acpi = []
    for f in sorted(glob.glob(os.path.join(dl, "*.aml"))):
        shutil.copy(f, os.path.join(O, "ACPI"))
        acpi.append({"Comment": os.path.basename(f), "Enabled": True, "Path": os.path.basename(f)})
    # kexts
    kx = os.path.join(w, "kx")
    shutil.rmtree(kx, ignore_errors=True)
    found = {}
    for z in glob.glob(os.path.join(dl, "*.zip")):
        if os.path.basename(z).startswith("OpenCore-"):
            continue
        d = os.path.join(kx, os.path.basename(z)[:-4])
        zipfile.ZipFile(z).extractall(d)
        found.update(find_kexts(d))
    kadd = []
    for name in b["kext_order"]:
        if name not in found:
            log(w, f"efi: kext {name} not in the downloads, skipped")
            continue
        shutil.copytree(found[name], os.path.join(O, "Kexts", f"{name}.kext"), symlinks=True)
        kadd += kext_entries(os.path.join(O, "Kexts"), name)
    # config.plist from OpenCore's own Sample.plist
    cfg = plistlib.load(open(os.path.join(oc, "Docs", "Sample.plist"), "rb"))
    cfg["ACPI"]["Add"] = acpi
    # optional ACPI renames (Arrandale's _OSI -> XOSI): entries copy the sample's own patch shape
    pbase = dict(cfg["ACPI"]["Patch"][0]) if cfg["ACPI"]["Patch"] else {}
    cfg["ACPI"]["Patch"] = [{**pbase, **{k: val(v) for k, v in p.items() if not k.startswith("_")}}
                            for p in b.get("acpi_patches", [])]
    for sec, q in b["quirks"].items():
        cfg[sec]["Quirks"].update(q)
    cfg["Booter"]["Patch"] = []
    cfg["DeviceProperties"]["Add"] = {k: {pk: val(pv) for pk, pv in v.items() if not pk.startswith("_")}
                                      for k, v in b["device_properties"].items()}
    cfg["DeviceProperties"]["Delete"] = {}
    cfg["Kernel"]["Add"] = kadd
    for k in ("Block", "Force", "Patch"):
        cfg["Kernel"][k] = []
    cfg["Misc"]["Boot"].update({"ShowPicker": True, "Timeout": 10, "PickerMode": "Builtin", "HideAuxiliary": False})
    cfg["Misc"]["Debug"].update({"AppleDebug": True, "ApplePanic": True, "Target": 3})
    cfg["Misc"]["Security"].update({"SecureBootModel": "Disabled", "Vault": "Optional", "ScanPolicy": 0,
                                    "AllowSetDefault": True, "BlacklistAppleUpdate": True})
    cfg["Misc"]["Entries"], cfg["Misc"]["Tools"] = [], [
        {"Arguments": "", "Auxiliary": True, "Comment": "OpenShell", "Enabled": True, "Flavour": "OpenShell:UEFIShell:Shell",
         "FullNvramAccess": False, "Name": "OpenShell", "Path": "OpenShell.efi", "RealPath": False, "TextMode": False}]
    nv = cfg["NVRAM"]["Add"]["7C436110-AB2A-4BBB-A880-FE41995C9F82"]
    nv["boot-args"] = b["boot_args"]
    nv["csr-active-config"] = bytes(4)
    nv["prev-lang:kbd"] = b"en-US:0"
    # driver entries copy the sample's own entry shape, so new OpenCore keys (HideVerbose in 1.0.8) come along
    base = dict(cfg["UEFI"]["Drivers"][0]) if cfg["UEFI"]["Drivers"] else {}
    cfg["UEFI"]["Drivers"] = [{**base, "Arguments": "", "Comment": d, "Enabled": True, "LoadEarly": False, "Path": d}
                              for d in b["drivers"] if d not in missing]
    cfg["UEFI"]["APFS"].update({"MinDate": -1, "MinVersion": -1})
    cfg["UEFI"]["ConnectDrivers"] = True
    cfg["UEFI"]["ReservedMemory"] = []
    # identity: generated here, kept out of any repo (private/identity.json, mode 600)
    priv = os.path.join(w, "private")
    os.makedirs(priv, mode=0o700, exist_ok=True)
    idp = os.path.join(priv, "identity.json")
    if os.path.exists(idp):
        ident = json.load(open(idp))
    else:
        serial, mlb = macserial(oc, b["smbios"], w)
        ident = {"model": b["smbios"], "serial": serial, "mlb": mlb, "uuid": str(uuid.uuid4()).upper(),
                 "rom": os.urandom(6).hex()}
        with open(idp, "w") as f:
            json.dump(ident, f)
        os.chmod(idp, 0o600)
    cfg["PlatformInfo"].update({k: v for k, v in b.get("platforminfo", {}).items() if not k.startswith("_")})
    g = cfg["PlatformInfo"]["Generic"]
    g["SystemProductName"] = ident["model"]
    if ident["serial"]:
        g["SystemSerialNumber"], g["MLB"] = ident["serial"], ident["mlb"]
    else:
        log(w, "efi: macserial gave no serial; SystemSerialNumber/MLB left as the sample's, fill them before macOS sign-in")
    g["SystemUUID"], g["ROM"] = ident["uuid"], bytes.fromhex(ident["rom"])
    with open(os.path.join(O, "config.plist"), "wb") as f:
        plistlib.dump(cfg, f)
    # check with OpenCore's own validator when it runs here
    ocv = os.path.join(oc, "Utilities", "ocvalidate", "ocvalidate.linux")
    rc = "not run"
    if os.path.exists(ocv):
        os.chmod(ocv, 0o755)
        try:
            r = subprocess.run([ocv, os.path.join(O, "config.plist")], capture_output=True, text=True, timeout=60)
            rc = f"exit {r.returncode}"
            with open(os.path.join(w, "ocvalidate.txt"), "w") as f:
                f.write(r.stdout + r.stderr)
            print("\n".join((r.stdout + r.stderr).strip().splitlines()[-12:]))
        except OSError as e:
            rc = f"did not run ({e})"
    size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(out) for f in fs)
    log(w, f"efi: EFI/OC built, {len(kadd)} kext entries, {len(acpi)} SSDTs, drivers {[d for d in b['drivers'] if d not in missing]}, "
           f"{size / 1e6:.1f} MB, ocvalidate {rc}")


# ---------------------------------------------------------------- write / bootentry
def mount_of(mnt):
    for line in rd("/proc/mounts").splitlines():
        dev, m, fs = line.split()[:3]
        if m == mnt:
            return dev, fs
    sys.exit(f"duality: {mnt} is not a mount point")


def cmd_write(a):
    w = a.work
    esp_dev, esp_fs = mount_of(a.esp)
    rec_dev, rec_fs = mount_of(a.rec)
    if esp_fs != "vfat":
        sys.exit(f"duality: {a.esp} is {esp_fs}, OpenCore needs the FAT partition")
    efi_mb = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(os.path.join(w, "EFI", "OC")) for f in fs) / 1e6
    rec_src = os.path.join(w, "com.apple.recovery.boot")
    rec_mb = sum(os.path.getsize(p) for p in glob.glob(os.path.join(rec_src, "*"))) / 1e6
    plan = [f"EFI/OC ({efi_mb:.1f} MB) -> {a.esp}/EFI/OC on {esp_dev} ({esp_fs}, {free_gb(a.esp) * 1000:.0f} MB free)",
            f"recovery ({rec_mb:.0f} MB) -> {a.rec}/com.apple.recovery.boot on {rec_dev} ({rec_fs}, {free_gb(a.rec) * 1000:.0f} MB free)",
            f"{a.esp}/EFI/BOOT (μ-tiny's loader) is left as it is"]
    for p in plan:
        log(w, "write plan: " + p)
    if free_gb(a.esp) * 1000 < efi_mb + 8 or free_gb(a.rec) * 1000 < rec_mb + 300:
        sys.exit("duality: not enough room (needs EFI + 8 MB on the FAT side, recovery + 300 MB on the other)")
    if not a.yes:
        print("dry run: add --yes to copy")
        return
    # μ-tiny mounts its boot partition read-only: remount rw for the copy, back to ro after
    ro = [m for m in rd("/proc/mounts").splitlines() if m.split()[1] == a.esp and "ro" in m.split()[3].split(",")]
    if ro:
        subprocess.run(["mount", "-o", "remount,rw", a.esp], check=True)
    try:
        # FAT ignores case: reuse μ-tiny's own efi/ folder name if it is lowercase
        top = next((d for d in os.listdir(a.esp) if d.lower() == "efi"), "EFI")
        shutil.rmtree(os.path.join(a.esp, top, "OC"), ignore_errors=True)
        shutil.copytree(os.path.join(w, "EFI", "OC"), os.path.join(a.esp, top, "OC"))
        subprocess.run(["sync"])
    finally:
        if ro:
            subprocess.run(["mount", "-o", "remount,ro", a.esp])
    dst = os.path.join(a.rec, "com.apple.recovery.boot")
    os.makedirs(dst, exist_ok=True)
    for p in glob.glob(os.path.join(rec_src, "*")):
        shutil.copy(p, dst)
        if sha256(p) != sha256(os.path.join(dst, os.path.basename(p))):
            sys.exit(f"duality: copy check failed for {os.path.basename(p)}")
    subprocess.run(["sync"])
    log(w, "write: done, copies checked by sha256")


def cmd_bootentry(a):
    cmd = ["efibootmgr", "-C", "-d", a.disk, "-p", str(a.part), "-L", "macOS (OpenCore)", "-l", r"\EFI\OC\OpenCore.efi"]
    log(a.work, "bootentry: " + " ".join(cmd) + "  (-C: added to the firmware menu, not first in BootOrder)")
    if not a.yes:
        print("dry run: add --yes to create it")
        return
    if not shutil.which("efibootmgr"):
        subprocess.run(["apk", "add", "-q", "efibootmgr"], check=True)
    subprocess.run(cmd, check=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["probe", "fetch", "efi", "write", "bootentry"])
    ap.add_argument("--work", default="/media/mustore/duality" if os.path.ismount("/media/mustore") else "/media/mudata/duality")
    ap.add_argument("--board", help="DMI product name, default: this machine's")
    ap.add_argument("--esp"), ap.add_argument("--rec"), ap.add_argument("--disk"), ap.add_argument("--part", type=int)
    ap.add_argument("--yes", action="store_true")
    a = ap.parse_args()
    if a.cmd == "write" and not (a.esp and a.rec):
        ap.error("write needs --esp and --rec")
    if a.cmd == "bootentry" and not (a.disk and a.part):
        ap.error("bootentry needs --disk and --part")
    {"probe": cmd_probe, "fetch": cmd_fetch, "efi": cmd_efi, "write": cmd_write, "bootentry": cmd_bootentry}[a.cmd](a)


if __name__ == "__main__":
    main()
