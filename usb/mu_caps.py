#!/usr/bin/env python3
"""mu_caps.py: this node's compute report for M.A.N.A.G.E.R. (Dan 12/10: "each system gets a mu-tiny report of compute
resources and potential tools that can run against the known chipsets and driverless walkarounds").

Runs last in `mu_job.sh gamut` (or alone: `sh mu_job.sh caps`). Three parts:
  1. chipset: CPU model + the instruction sets tools care about, RAM free after mu-tiny's own base, every GPU (PCI id),
     the video engine's VA-API profiles (decode / encode / scaler per codec), Vulkan device + driver, OpenCL.
  2. measured: the speeds this node's own job logs recorded (LLM, speech, vision, TTS, video, Julia, numpy).
  3. tools: each known tool matched against 1 and 2. status = measured (a job log has its number), ready (the
     hardware path is present, not run yet), no (with the reason). Every GPU path here is Mesa or another open
     driver that ships in the image: nothing to install from a vendor ("driverless").
Writes <kit>/reports/<host>.caps.json (for the orchestrator) and <host>.caps.txt (for people); prints CAPS lines.
No network, no personal data: hardware ids, speeds and tool names only. Stdlib only (runs on any µ node).
"""
import glob, json, os, re, socket, subprocess, sys, time

K = os.path.dirname(os.path.abspath(__file__))
H = socket.gethostname()
CPU_FLAGS = ("sse4_2", "avx", "avx2", "fma", "f16c", "avx512f", "avx_vnni", "aes")
CODECS = (("H264", "H.264"), ("HEVCMain10", "H.265 10-bit"), ("HEVCMain", "H.265"), ("VP9", "VP9"), ("AV1", "AV1"),
          ("MPEG2", "MPEG-2"), ("VC1", "VC-1"), ("JPEG", "JPEG"))


def sh(cmd, t=30):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=t).stdout
    except Exception:
        return ""


def cpu():
    txt = open("/proc/cpuinfo").read()
    model = (re.search(r"^model name\s*:\s*(.+)$", txt, re.M) or re.search(r"^Hardware\s*:\s*(.+)$", txt, re.M))
    flags = set((re.search(r"^flags\s*:\s*(.+)$", txt, re.M) or re.search(r"^Features\s*:\s*(.+)$", txt, re.M)
                 or re.match("()", "")).group(1).split())
    return {"model": re.sub(r"\s+", " ", model.group(1)).strip() if model else "?", "threads": os.cpu_count(),
            "flags": [f for f in CPU_FLAGS if f in flags], "arch": os.uname().machine}


def ram():
    m = {l.split(":")[0]: int(l.split()[1]) // 1024 for l in open("/proc/meminfo") if l.split()[1:2]}
    return {"total_mb": m.get("MemTotal", 0), "available_mb": m.get("MemAvailable", 0)}


def gpus():
    out = []
    for l in sh("lspci -nn 2>/dev/null").splitlines():
        if re.search(r"VGA|3D controller|Display controller", l):
            ids = re.findall(r"\[([0-9a-f]{4}):([0-9a-f]{4})\]", l)
            out.append({"pci": l.split()[0], "name": l.split(": ", 1)[-1][:120],
                        "vendor_id": ids[-1][0] if ids else "", "device_id": ids[-1][1] if ids else ""})
    return out


def vaapi():
    v = {"driver": "", "decode": [], "encode": [], "scaler": False}
    txt = sh("vainfo 2>/dev/null")
    d = re.search(r"Driver version:\s*(.+)", txt)
    v["driver"] = d.group(1).strip()[:120] if d else ""
    for prof, ep in re.findall(r"VAProfile(\w+)\s*:\s*VAEntrypoint(\w+)", txt):
        name = next((n for k, n in CODECS if prof.startswith(k)), None)
        if prof == "None" and ep == "VideoProc":
            v["scaler"] = True
        elif name and ep == "VLD" and name not in v["decode"]:
            v["decode"].append(name)
        elif name and ep.startswith("Enc") and name not in v["encode"]:
            v["encode"].append(name)
    return v


def vulkan():
    out, t = [], {}
    for l in sh("vulkaninfo --summary 2>/dev/null").splitlines():
        m = re.match(r"\s*(deviceName|deviceType|driverName|apiVersion)\s*=\s*(.+)", l)
        if m:
            t[m.group(1)] = m.group(2).strip()
            if m.group(1) == "driverName":
                if "CPU" not in t.get("deviceType", "") and "llvmpipe" not in t.get("deviceName", ""):
                    out.append({"device": t.get("deviceName", ""), "driver": t["driverName"], "api": t.get("apiVersion", "")})
                t = {}
    if not out:   # vulkaninfo crashes on some old GPUs (RADV KABINI 12/10); the boot check (fsrvk info) wrote /run/mu-vk
        try:
            v = open("/run/mu-vk").read().strip()
        except OSError:
            v = ""
        if v.startswith("yes "):
            d = re.match(r"yes (.+?)(?: \((.+)\))?$", v)
            out.append({"device": d.group(1), "driver": d.group(2) or "", "api": "", "from": "/run/mu-vk"})
    return out


def gpu_math():
    """ext/igpu (job igpu) ran GLES2 shader math and OpenCL matmul on the GPU, both checked against numpy."""
    r = os.path.join(K, "reports", H + ".igpu.txt")
    g = {"gles2_gflops": None, "opencl_gflops": None, "gles2_line": "no igpu report yet", "opencl_line": "no igpu report yet"}
    if not os.path.exists(r):
        return g
    for l in open(r, errors="replace"):
        l = l.strip()
        if l.startswith("ALU"):
            g["gles2_line"] = l[:170]
            x = re.search(r"([\d.]+) GFLOPS.*check vs numpy: OK", l)
            g["gles2_gflops"] = float(x.group(1)) if x else None
        elif l.startswith("OPENCL"):
            g["opencl_line"] = l[:170]
            x = re.search(r"([\d.]+) GFLOPS, check vs numpy OK", l)
            g["opencl_gflops"] = float(x.group(1)) if x else None
    if g["opencl_line"] == "no igpu report yet":
        g["opencl_line"] = "no OpenCL on this GPU"
    gr = os.path.join(K, "reports", H + ".glcompute.txt")   # ext/gles2 matmul (job glcompute, Dan 12/11)
    g["glcompute_gflops"], g["glcompute_line"] = None, "no glcompute report yet"
    if os.path.exists(gr):
        ls = [l.strip() for l in open(gr, errors="replace") if l.startswith("GLCOMPUTE") and " OK " in l]
        if ls:
            best = max(ls, key=lambda l: float((re.search(r"([\d.]+) GFLOPS", l) or [0, 0])[1]))
            g["glcompute_gflops"] = float(re.search(r"([\d.]+) GFLOPS", best).group(1)); g["glcompute_line"] = best[:200]
    return g


def jobs_dir():
    for d in ("/media/mu-user/jobs", "/media/mudata/mu/jobs", os.path.join(K, "jobs"), "/tmp/jobs"):
        if os.path.isdir(d):
            return d
    return None


def measured():
    d, m = jobs_dir(), {}
    if not d:
        return m
    pats = {"llm": r"^LLM TOTAL .*", "asr": r"^ASR TOTAL .*", "video": r"^VIDEO .*", "vision": r"^VISION .*",
            "tts": r"^TTS .*", "julia": r"^JULIA16 .*", "numpy": r"^numpy .*GFLOPS.*"}
    for job in ("ai", "llm2", "video", "vision", "julia", "numpy"):
        logs = sorted(glob.glob(os.path.join(d, f"*_{H}_{job}.log")))
        if not logs:
            continue
        txt = open(logs[-1], errors="replace").read()
        for k, p in pats.items():
            for l in re.findall(p, txt, re.M):
                m.setdefault(k, [])
                if l.strip() not in m[k]:
                    m[k].append(l.strip()[:200])
        m.setdefault("logs", []).append(os.path.basename(logs[-1]))
    gr = os.path.join(K, "reports", H + ".llmvk.txt")   # job llmvk: llama.cpp on each Vulkan GPU (Dan 12/11)
    for l in (open(gr, errors="replace") if os.path.exists(gr) else []):
        x = re.match(r"LLMVK (\S+) (.+?): pp512 ([\d.]+) tok/s, generate ([\d.]+) tok/s", l)
        if not x: continue
        # Keep the cpu line too: the home screen's CPU best reads it (12/12: Inspiron showed "BEST CPU -", Acer 1.8 not 3.2).
        m.setdefault("llmvk", []).append(l.strip()[:200])
        if x.group(2) != "cpu":   # the race beacon takes the max "generate" of lines holding "decisions"
            m.setdefault("llm", []).append(f"LLM TOTAL {x.group(1)} decisions vulkan {x.group(2)}, prompt {x.group(3)} tok/s, generate {x.group(4)} tok/s")
    return m


def num(pat, lines):
    for l in lines or []:
        x = re.search(pat, l)
        if x:
            return float(x.group(1))
    return None


def tools(c, r, g, va, vk, cl, m):
    T = []
    add = lambda tool, use, status, why: T.append({"tool": tool, "use": use, "status": status, "why": why})
    vks = ", ".join(f"{x['device']} ({x['driver']})" for x in vk)
    vid = m.get("video", [])
    # video engine (fixed-function block, VA-API)
    h264e = num(r"vaapi encode h264\s+([\d.]+) fps", vid)
    if "H.264" in va["encode"]:
        st = "measured" if h264e else "ready"
        why = f"{h264e:g} fps 1080p H.264 on the video engine" if h264e else "video engine encodes H.264 (VA-API)"
        for tool, use in (("tdarr-node h264_vaapi", "batch H.264 transcodes (old DVDs/AVI to MP4)"),
                          ("jellyfin vaapi", "media server: H.264 streams to phones/TVs"),
                          ("sunshine", "game/desktop streaming host for Moonlight"),
                          ("ffmpeg h264_vaapi proxies", "small preview copies of long clips")):
            add(tool, use, st, why)
    else:
        add("tdarr-node h264_vaapi", "GPU H.264 transcodes", "no", "video engine has no H.264 encode")
    if "H.265" in va["encode"] or "H.265 10-bit" in va["encode"]:
        e = num(r"vaapi encode hevc\s+([\d.]+) fps", vid)
        add("tdarr-node hevc_vaapi", "H.265 shrink (mu01 plugin)" + (" incl. 10-bit" if "H.265 10-bit" in va["encode"] else ""),
            "measured" if e else "ready", f"{e:g} fps" if e else "video engine encodes H.265")
    else:
        add("tdarr-node hevc_vaapi", "H.265 shrink (mu01 plugin)", "no", "no H.265 encode on this video engine: Tower P2000 does it")
    if "H.264" in va["decode"]:
        add("frigate / go2rtc", "camera recording: H.264 decode on GPU, detection on CPU", "ready", "video engine decodes H.264")
    if "MPEG-2" in va["decode"] and "H.264" in va["encode"]:
        add("dvd -> h264 all-GPU", "MPEG-2 decode + H.264 encode both on the video engine", "ready", "MPEG-2 decode + H.264 encode")
    if va["scaler"]:
        add("ffmpeg scale_vaapi", "resize/convert on GPU (thumbnails, proxies)", "ready", "VA-API VideoProc present")
    if va["decode"] and "H.265" not in va["decode"]:
        add("h265 decode on GPU", "phone/dash H.265 clips", "no", "video engine cannot decode H.265: CPU only")
    # shader cores (Vulkan / OpenCL through Mesa)
    if vk:
        for tool, use in (("llama.cpp vulkan", "small LLMs on the GPU (prompt reading gains most)"),
                          ("whisper.cpp vulkan", "speech-to-text on the GPU"),
                          ("ncnn-vulkan (Real-ESRGAN, RIFE)", "upscale old video/photos, frame interpolation"),
                          ("fsr / vkbasalt", "game upscaling (gaming bonus)")):
            if tool == "llama.cpp vulkan" and m.get("llmvk"):
                for l in m["llmvk"]:
                    x = re.match(r"LLMVK (\S+) (.+?): pp512 ([\d.]+) tok/s, generate ([\d.]+) tok/s", l)
                    if not x or x.group(2) == "cpu": continue
                    add(tool, use, "measured", f"{x.group(1)} on {x.group(2)}: prompt {x.group(3)} tok/s, generate {x.group(4)} tok/s")
                continue
            add(tool, use, "ready", f"Vulkan on {vks}: Mesa driver in the image, no vendor install")
    else:
        add("vulkan compute", "llama.cpp / whisper.cpp / ncnn on the GPU", "no", "no Vulkan GPU (too old for any Vulkan driver, or none)")
    if cl["opencl_gflops"]:
        add("opencl (Mesa rusticl)", "GPU math: matmul, darktable, OpenCL tools", "measured",
            f"{cl['opencl_gflops']:g} GFLOPS matmul, checked against numpy")
    if cl.get("glcompute_gflops"):
        add("gles matmul (mu glcompute)", "matrix multiply on the GPU without Vulkan/OpenCL (GLES2 packed or GLES3 float)",
            "measured", f"{cl['glcompute_gflops']:g} GFLOPS 1024^3, checked against numpy")
    if cl["gles2_gflops"]:
        add("gles2 shader math (mu igpu)", "GPU math through plain OpenGL ES 2: works where Vulkan/OpenCL do not",
            "measured", f"{cl['gles2_gflops']:g} GFLOPS, checked against numpy")
    # CPU paths
    llm = [l for l in m.get("llm", []) if " vulkan " not in l]   # CPU best only; GPU lines come from the llmvk report
    best = max(((float(x.group(2)), x.group(1)) for x in (re.search(r"LLM TOTAL (\S+).*generate ([\d.]+) tok/s", l) for l in llm) if x and float(x.group(2)) > 0), default=None)
    broken = [re.search(r"LLM TOTAL (\S+)", l).group(1) for l in llm if re.search(r"generate 0\.0 tok/s", l)]
    if best:
        add("llama.cpp cpu", "small LLM chat/decisions", "measured",
            f"best {best[1]} at {best[0]:g} tok/s" + (" (interactive)" if best[0] >= 10 else " (batch only)")
            + (f"; 0.0 tok/s bug: {', '.join(broken)}" if broken else ""))
    fit = int(r["available_mb"] * 0.7)
    add("llm size fit", "largest Q4 model that fits in free RAM", "ready", f"about {fit} MB of model ({r['available_mb']} MB free)")
    asr = num(r"RTF ([\d.]+)", m.get("asr"))
    if asr:
        add("whisper cpu", "speech-to-text", "measured", f"RTF {asr:g} ({'faster' if asr < 1 else 'slower'} than real time)")
    yolo = num(r"= ([\d.]+) fps", m.get("vision"))
    if yolo:
        add("yolo openvino cpu", "object detection", "measured", f"{yolo:g} fps small model")
    jr = os.path.join(K, "reports", H + ".julia.txt")
    jl = [l.strip() for l in open(jr, errors="replace")] if os.path.exists(jr) else []
    short = min((float(x.group(1)) for x in (re.search(r"tokens=3\d best ([\d.]+) ms", l) for l in jl) if x), default=None)
    if m.get("julia") or short:
        add("julia/joannai (julia.c)", "AgentsView answer picker", "measured",
            (m["julia"][0][:100] + "; " if m.get("julia") else "") + (f"{short:g} ms per short decision" if short else ""))
    if "avx2" not in c["flags"]:
        add("avx2 fast paths", "llama.cpp/OpenVINO/x265 SIMD", "no", "CPU has no AVX2: expect 3-4x slower than AVX2 boxes")
    return T


def main():
    c, r, g, va, vk, cl, m = cpu(), ram(), gpus(), vaapi(), vulkan(), gpu_math(), measured()
    kit = ""
    for p in (os.path.join(K, ".pushed"), os.path.join(K, "VERSION")):
        if os.path.exists(p):
            kit = open(p).read().split()[0] if open(p).read().split() else ""
            break
    rep = {"host": H, "when": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "kit": kit, "cpu": c, "ram": r, "gpus": g,
           "video_engine": va, "vulkan": vk, "gpu_math": cl, "measured": m, "tools": tools(c, r, g, va, vk, cl, m)}
    os.makedirs(os.path.join(K, "reports"), exist_ok=True)
    base = os.path.join(K, "reports", H + ".caps")
    json.dump(rep, open(base + ".json", "w"), indent=1)
    L = [f"µ compute report: {H}  ({rep['when']}, kit {kit or '?'})",
         f"CPU  {c['model']}, {c['threads']} threads, {' '.join(c['flags']) or 'no SIMD flags'}",
         f"RAM  {r['total_mb']} MB, {r['available_mb']} MB free after mu-tiny",
         *[f"GPU  {x['name']} [{x['vendor_id']}:{x['device_id']}]" for x in g],
         f"VIDEO decode {', '.join(va['decode']) or 'none'} | encode {', '.join(va['encode']) or 'none'}"
         f"{' | scaler' if va['scaler'] else ''}  ({va['driver'] or 'no VA-API'})",
         f"VULKAN {', '.join(x['device'] + ' / ' + x['driver'] for x in vk) or 'none'}",
         f"GPU MATH gles2 {cl['gles2_gflops'] or '-'} GFLOPS | opencl {cl['opencl_gflops'] or '-'} GFLOPS | gles matmul {cl.get('glcompute_gflops') or '-'} GFLOPS", "", "TOOLS (measured = this node ran it; ready = hardware path present, not run yet)"]
    order = {"measured": 0, "ready": 1, "no": 2}
    for t in sorted(rep["tools"], key=lambda t: order[t["status"]]):
        L.append(f"  [{t['status']:8}] {t['tool']:34} {t['use']}  -- {t['why']}")
    open(base + ".txt", "w").write("\n".join(L) + "\n")
    print("\n".join(L))
    n = {s: sum(t["status"] == s for t in rep["tools"]) for s in order}
    print(f"CAPS {H} measured={n['measured']} ready={n['ready']} no={n['no']} report={base}.json")


if __name__ == "__main__":
    sys.exit(main())
