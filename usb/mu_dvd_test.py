#!/usr/bin/env python3
"""mu_dvd_test.py: DVD -> H.264 on this node, all-GPU vs mixed vs all-CPU (Dan 12/10: "run the DVD to h264 all-GPU test").

Makes its own 60 s DVD-spec source (720x480, 29.97 fps, interlaced MPEG-2 6 Mbps + AC3 192k; test pattern + grain, no
real disc needed), then times four ways to H.264 (audio copied, as a DVD rip keeps its AC3):
  gpu-480   MPEG-2 decode, deinterlace, H.264 encode all on the video engine (VA-API), 720x480
  gpu-720   same + GPU upscale to 1280x720
  mix       CPU decode + yadif, GPU H.264 encode
  cpu       CPU decode + yadif + libx264 veryfast CRF 20 (the baseline any box can do)
Per way: wall s, CPU s used (children rusage), fps and x real time, output MB, SSIM vs the deinterlaced source.
Report: <kit>/reports/<host>.dvd.txt, lines start "VIDEO dvd" (mu_caps.py reads them). Run as root: doas python3 -I mu_dvd_test.py
"""
import glob, os, re, resource, socket, subprocess, sys, time

K = os.path.dirname(os.path.abspath(__file__))
H = socket.gethostname()
W = "/tmp/mu_dvd"
SRC = f"{W}/dvd_src.mpg"
SECS, FPS = 60, 30000 / 1001
DEV = (sorted(glob.glob("/dev/dri/renderD*")) or ["/dev/dri/renderD128"])[0]


def run(args, t=600):
    """t: a 60 s clip that is not done in 10 min is hung, not slow (12/10 Inspiron: the yadif+hwupload+h264_vaapi way sat
    the whole 30 min and the uncaught timeout lost every result)."""
    r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
    w0 = time.time()
    try:
        p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-y"] + args, capture_output=True, text=True, timeout=t)
        rc, err = p.returncode, p.stderr.strip()
    except subprocess.TimeoutExpired:
        rc, err = 124, f"hung: no exit after {t} s (killed)"
    r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
    return rc, time.time() - w0, (r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime), err


def ssim(out, scale):
    vf = f"[0:v]{'scale=720:480,' if scale else ''}format=yuv420p[a];[1:v]yadif,format=yuv420p[b];[a][b]ssim"
    p = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", out, "-i", SRC, "-filter_complex", vf, "-an", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=1800)
    m = re.search(r"All:([\d.]+)", p.stderr)
    return float(m.group(1)) if m else None


def main():
    os.makedirs(W, exist_ok=True)
    L = [f"== dvd on {H}, {time.strftime('%Y-%m-%d %H:%M:%S')}, VA device {DEV}"]
    if not os.path.exists(SRC):
        rc, _, _, e = run(["-f", "lavfi", "-i", f"testsrc2=s=720x480:r=30000/1001", "-f", "lavfi", "-i", "sine=f=440:sample_rate=48000",
                           "-t", str(SECS), "-vf", "noise=alls=8:allf=t,setfield=tff", "-c:v", "mpeg2video", "-b:v", "6M",
                           "-maxrate", "9.8M", "-bufsize", "1835k", "-g", "15", "-bf", "2", "-flags", "+ilme+ildct", "-top", "1",
                           "-aspect", "4:3", "-c:a", "ac3", "-b:a", "192k", "-ac", "2", "-f", "dvd", SRC])
        if rc:
            print("\n".join(L + [f"VIDEO dvd source FAILED: {e[-200:]}"])); return 1
    print(L[0], flush=True)
    L.append(f"source: {SECS} s 720x480i 29.97 MPEG-2 6 Mbps + AC3, {os.path.getsize(SRC) / 1e6:.1f} MB")
    print(L[-1], flush=True)
    hw = ["-hwaccel", "vaapi", "-hwaccel_device", DEV, "-hwaccel_output_format", "vaapi"]
    enc = ["-c:v", "h264_vaapi", "-qp", "22", "-c:a", "copy"]
    ways = [("gpu-480", hw + ["-i", SRC, "-vf", "deinterlace_vaapi"] + enc, False),
            ("gpu-720", hw + ["-i", SRC, "-vf", "deinterlace_vaapi,scale_vaapi=w=1280:h=720"] + enc, True),
            ("mix", ["-vaapi_device", DEV, "-i", SRC, "-vf", "yadif,format=nv12,hwupload"] + enc, False),
            ("cpu", ["-i", SRC, "-vf", "yadif", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-c:a", "copy"], False)]
    frames = round(SECS * FPS)
    for name, args, scaled in ways:
        out = f"{W}/out_{name}.mkv"
        rc, wall, cpu, err = run(args + [out])
        if rc and rc != 124 and name.startswith("gpu"):   # some VA drivers have no deinterlacer: retry without it, and say so
            a2 = [x if not x.startswith("deinterlace_vaapi") else x.replace("deinterlace_vaapi,", "").replace("deinterlace_vaapi", "null")
                  for x in args]
            rc, wall, cpu, _ = run(a2 + [out])
            name += " (no GPU deinterlacer)" if not rc else ""
        if rc:
            L.append(f"VIDEO dvd {name:30} FAILED: {err.splitlines()[-1][:150] if err else 'rc ' + str(rc)}")
            print(L[-1], flush=True)
            continue
        s = ssim(out, scaled)
        L.append(f"VIDEO dvd {name:30} {frames / wall:6.1f} fps = {SECS / wall:5.2f}x real time, CPU {cpu:5.1f} s of {wall:5.1f} s wall "
                 f"({100 * cpu / wall / os.cpu_count():3.0f}% of {os.cpu_count()} threads), {os.path.getsize(out) / 1e6:5.1f} MB, "
                 f"SSIM {s if s is not None else '?'}; a 2 h DVD takes {7200 / (SECS / wall) / 60:.0f} min")
        print(L[-1], flush=True)   # each way as it finishes, so a later hang cannot lose it
    os.makedirs(os.path.join(K, "reports"), exist_ok=True)
    open(os.path.join(K, "reports", H + ".dvd.txt"), "w").write("\n".join(L) + "\n")
    print("== report " + os.path.join(K, "reports", H + ".dvd.txt"))


if __name__ == "__main__":
    sys.exit(main())
