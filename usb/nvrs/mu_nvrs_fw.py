#!/usr/bin/env python3
"""mu_nvrs_fw.py: get nvidia_rs's pre-GSP firmware (Maxwell/Pascal/Volta) on the box itself, no NVIDIA files shipped (Dan 12/11).

nvdriver (nvidia_rs.ko) is clean-room, but Maxwell/Pascal/Volta still need NVIDIA's own falcon firmware, which lives inside
nv-kernel.o_binary in NVIDIA's 580.178.04 driver package. mu-tiny never carries it: this script pulls only that one file
out of the package and runs nvdriver's extractor on it.

How (measured 12/11): the .run is a shell header + one zstd tar. NVIDIA's server takes byte ranges, so we fetch from the
payload offset, stream it through zstd and tar, and hang up as soon as nv-kernel.o_binary is out: ~96 MB of the 397 MB
package. A .run you already have (on MU-USER, MUDATA, or given with --run) is used instead, with no network at all.

Mirrors (Dan 12/12): MU_NVRS_URL="<base> [<base> ...]" is tried first, in order, then NVIDIA. A base stands in for
https://download.nvidia.com and keeps NVIDIA's layout (<base>/XFree86/Linux-x86_64/<ver>/NVIDIA-Linux-x86_64-<ver>.run),
e.g. the lab's Tower copy http://192.168.1.2:8099/nvidia. A mirror that is down, slow to answer or ignores byte ranges is
skipped. The firmware sha256 checks below hold whichever server answered, so a wrong mirror cannot slip anything in.

Output: <out>/nvidia-rs/580.178.04/{gp10x,gp100,gm20x,gv100}.fw, each checked against the sha256 below; the 112 MB
nv-kernel.o_binary is deleted afterwards. Point the kernel at <out> (firmware_class.path) and nvidia_rs finds them.
"""
import argparse, hashlib, os, re, shutil, subprocess, sys, tarfile, tempfile, urllib.request

VER = "580.178.04"
NVIDIA = "https://download.nvidia.com"
PATH = f"/XFree86/Linux-x86_64/{VER}/NVIDIA-Linux-x86_64-{VER}.run"
URL = NVIDIA + PATH
RUN_SHA256 = "5975a86ee45bffcb626f51ae33d1169b108186a2ea47ad651e72f13fa4b6d6f9"  # NVIDIA's .run.sha256sum (full file only)
MEMBER = "kernel/nvidia/nv-kernel.o_binary"
# Firmware packs from nvdriver tools/extract_gv100_firmware.py on this exact object (M4RV, 12/11).
FW_SHA256 = {
    "gp10x": "078a9f46aea99e144f9c1a3820ffb63673e0e24bfe800e5e745baf21f079b360",
    "gp100": "b61c875bf3baeee493bc446c128b8f7a16ba86fe43c802fe41d5f4c4480e8f5c",
    "gm20x": "57a65111d17cb6c8bddd6dafb0603a16c0d0a5d6ac7f2c53db1d3ef95bd6d0ba",
    "gv100": "681b0cee99790916693178bafef281d648113f6f653abb5a50ac9e43f803aecc",
}
HERE = os.path.dirname(os.path.abspath(__file__))


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def payload_offset(head):
    """Byte offset of the zstd payload: the header's skip=N means `tail -n +N`, so it starts after N-1 newlines."""
    m = re.search(rb"^skip=(\d+)$", head, re.M)
    if not m:
        sys.exit("nvrs-fw: no skip= line in the .run header")
    pos = 0
    for _ in range(int(m.group(1)) - 1):
        pos = head.index(b"\n", pos) + 1
    if head[pos:pos + 4] != b"\x28\xb5\x2f\xfd":
        sys.exit("nvrs-fw: payload is not zstd where the header says")
    return pos


def open_source(run):
    """Return (byte stream positioned at the payload, description)."""
    if run:
        f = open(run, "rb")
        head = f.read(1 << 20)
        f.seek(payload_offset(head))
        return f, f"local {run}"
    mirrors = [b.rstrip("/") for b in os.environ.get("MU_NVRS_URL", "").split() if b.rstrip("/") != NVIDIA]
    last = None
    for base in mirrors + [NVIDIA]:
        url, t = base + PATH, (8 if base != NVIDIA else 60)
        try:
            req = urllib.request.Request(url, headers={"Range": "bytes=0-1048575", "User-Agent": "mu-tiny"})
            r = urllib.request.urlopen(req, timeout=t)
            if r.status != 206:
                raise OSError(f"HTTP {r.status}, no byte ranges")
            head = r.read()
            off = payload_offset(head)
            req = urllib.request.Request(url, headers={"Range": f"bytes={off}-", "User-Agent": "mu-tiny"})
            r = urllib.request.urlopen(req, timeout=t)
            if r.status != 206:
                raise OSError(f"HTTP {r.status}, no byte ranges")
            return r, f"{url} (partial, from byte {off})"
        except (OSError, ValueError, SystemExit) as e:   # URLError, timeouts, refusals; SystemExit = bad .run header
            last = e
            if base != NVIDIA:
                print(f"nvrs-fw: mirror {base} skipped ({e})", file=sys.stderr)
    sys.exit(f"nvrs-fw: no server gave the package ({last})")


def pull_member(src, dst):
    """Stream src -> zstd -d -> tar, write MEMBER to dst, stop reading as soon as it is out. Returns compressed bytes read."""
    z = subprocess.Popen(["zstd", "-dcq"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    fed = 0
    import threading
    done = threading.Event()

    def feed():
        nonlocal fed
        try:
            while not done.is_set():
                b = src.read(1 << 16)
                if not b:
                    break
                fed += len(b)
                z.stdin.write(b)
        except (BrokenPipeError, ValueError, OSError):
            pass
        finally:
            try:
                z.stdin.close()
            except OSError:
                pass

    th = threading.Thread(target=feed, daemon=True)
    th.start()
    found = False
    with tarfile.open(fileobj=z.stdout, mode="r|") as t:
        for m in t:
            if m.name.endswith(MEMBER) and m.isfile():
                with t.extractfile(m) as fi, open(dst, "wb") as fo:
                    shutil.copyfileobj(fi, fo, 1 << 20)
                found = True
                break
    done.set()
    z.kill()
    src.close()
    th.join(5)
    if not found:
        sys.exit(f"nvrs-fw: {MEMBER} not found in the package")
    return fed


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", required=True, help="firmware root (gets nvidia-rs/<ver>/*.fw)")
    ap.add_argument("--run", help=f"an NVIDIA-Linux-x86_64-{VER}.run you already have (no download)")
    ap.add_argument("--work", help="scratch dir for the 112 MB object (default: under --out)")
    a = ap.parse_args()
    fwdir = os.path.join(a.out, "nvidia-rs", VER)
    if all(os.path.isfile(os.path.join(fwdir, f + ".fw")) and sha(os.path.join(fwdir, f + ".fw")) == s for f, s in FW_SHA256.items()):
        print(f"NVRS_FW_OK {fwdir} (already there)")
        return
    if a.run and sha(a.run) != RUN_SHA256:
        sys.exit(f"nvrs-fw: {a.run} is not NVIDIA's {VER} .run (sha256 mismatch)")
    os.makedirs(fwdir, exist_ok=True)
    work = tempfile.mkdtemp(prefix=".nvrs-", dir=a.work or a.out)
    obj = os.path.join(work, "nv-kernel.o_binary")
    try:
        src, what = open_source(a.run)
        n = pull_member(src, obj)
        print(f"nvrs-fw: {MEMBER} ({os.path.getsize(obj) // 1048576} MB) from {what}, {n / 1e6:.0f} MB compressed read")
        ex = os.path.join(HERE, "extract_gv100_firmware.py")
        for fam, want in FW_SHA256.items():
            out = os.path.join(fwdir, fam + ".fw")
            subprocess.run([sys.executable, "-I", ex, "--rm-object", obj, "--family", fam, "--out", out,
                            "--manifest", os.path.join(work, fam + ".json")], check=True, stdout=subprocess.DEVNULL)
            got = sha(out)
            if got != want:
                os.remove(out)
                sys.exit(f"nvrs-fw: {fam}.fw sha256 {got[:16]} is not the known {want[:16]}; removed")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print(f"NVRS_FW_OK {fwdir}: " + " ".join(sorted(FW_SHA256)))


if __name__ == "__main__":
    main()
