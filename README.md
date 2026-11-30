# M.U.T.I.N.Y.

**Mothballed Units Turned Into Networked Yield** · *µ's ¬ Q'B'N'R* (µ's Not Kubernetes)

<sub>repo: mu-tiny</sub>

**GPU compute on Alpine, no libcuda.** A small musl container (runs on Docker; GPU compute via tinygrad, MIT) that runs GPU compute and YOLO26 on an
NVIDIA Ada card (RTX 4060 Ti) through tinygrad's own NVIDIA driver path, with only the NVIDIA open kernel module on the host.
Other generations on this path are untested. Two older cards (Pascal, Kepler) run separately with no NVIDIA driver; see Tested.

![M.U.T.I.N.Y. on an old CRT](docs/mu-tiny-crt.svg)

## Boot demo

[![M.U.T.I.N.Y. boot demo, rendered on a 2013 GeForce GT 745M with no NVIDIA driver](docs/mu-tiny-demo-poster.png)](docs/mu-tiny-demo.mp4)

Rendered on the GPU (OpenGL ES on nouveau, no X, no NVIDIA driver) by `usb/mu_demo_gl.py`: ray-traced CD-R, ray-marched µ cube,
copper bars and a sine scroller, then the card's own name on a 3D slab that shatters into falling shards. Dithered to a
16-colour palette, with an original SID-style tune. Press **SHIFT+D** on a booted node.
Video: [MP4](docs/mu-tiny-demo.mp4) · [WebM](docs/mu-tiny-demo.webm)

## Problem
NVIDIA's CUDA userspace (libcuda, nvrtc, nvJitLink) is built for glibc only, so an Alpine (musl) image can't use the GPU
the usual way. That blocks a tiny, boot-from-USB or netboot compute image.

## Brainstorm
- Debian/Ubuntu image with CUDA. Works, but large and needs NVIDIA's userspace. Kept as the fallback.
- A VM per GPU. Rejected: heavy, and the host only needs the kernel module anyway.
- tinygrad's NV backend with Mesa's open NAK compiler: talks to the kernel module directly. Chosen.
- Alpine's own LLVM as the compiler: not possible, tinygrad's NV backend has no LLVM renderer.

## Solution
- `python:3.12-alpine` + `gcompat libstdc++ llvm-libs`, the tinymesa wheel forced in, and a 16 KB shim
  (`glibcshim.c`: `fcntl64`, `__res_init`) that gcompat lacks.
- Two one-line tinygrad fixes (`patch_nak.sh`). The second is Cintu07's, see Known wrong results. The first: most NAK kernels need no local memory, so tinygrad asked for a 0-byte buffer
  ("alloc size must be positive, getting 0"). The patch sets a 2 MB minimum.
- Only `--device /dev/nvidia0 /dev/nvidiactl /dev/nvidia-uvm`: no nvidia container runtime, no libcuda.
- `DEV="NV:NAK;CPU:LLVM"`: GPU kernels through NAK, the few CPU-side kernels through the same libLLVM, so no clang in the image.
- Tested on an RTX 4060 Ti (Ada), driver 595: 2048x2048 matmul 2,094-2,293 GFLOPS (matches numpy); YOLO26l ONNX at
  640x384 about 39-40 ms per frame, boxes within 0.1 px of ultralytics. Image 606 MB, models mounted at run time.

## Known wrong results
**Fixed in v0.1.1. v0.1.0 computes wrong answers in some kernels on the NV + NAK path (found 2026-11-30).** Five of tinygrad's
`test_custom_kernel.py` tests fail on the 4060 Ti, the same on musl and glibc and with either memory fix: `test_sum_int`
(8 instead of 15), `test_gemm`, `test_gemm_backward`, `test_gemm_backward_custom`, `test_range_bound_after_outer_range`.
The CPU passes them.
- **Cause, found first by [Cintu07](https://github.com/Cintu07) on 2026-09-22 in [tinygrad #18356](https://github.com/tinygrad/tinygrad/pull/18356)**
  (on Qualcomm; closed, not merged): tinygrad's NIR renderer (`renderer/nir.py`) marks every global load as safe to reorder, so a loop
  that reads and writes the same buffer can read a stale value. That PR had not been checked on NAK.
- **Checked here on NAK (RTX 4060 Ti, tinygrad c7e030726, glibc, with the memory fix):** without #18356 5 failed, 79 passed; with its
  one-line change 84 passed, 0 failed, three runs of three. `test_tiny` 20 of 20, `test_ops` 348 passed and the same 3 failed as on the
  CPU, matmul matches numpy at 2,258-2,292 GFLOPS. It is separate from the memory fix.
- **v0.1.1 carries that change** (`patch_nak.sh`). Checked in the released image on Alpine: `custom_kernel` 84 passed, 0 failed, three runs
  of three; the same tests in the v0.1.0 image give 5 failed. The matmul and YOLO results here were each checked against numpy or ultralytics. Check your own kernels too.

## Tested
| Card | Path | Result |
|---|---|---|
| RTX 4060 Ti (Ada) | NVIDIA open module 595, tinygrad NV + NAK | 2048² matmul 2,094-2,293 GFLOPS (matches numpy), YOLO26l 39-40 ms/frame |
| RTX 4060 Ti, tinygrad's tests | glibc, with the fix | `test_ops`: **348 passed, 3 failed** (the same 3 fail on the CPU); `test_tiny` 20 of 20 |
| RTX 4060 Ti, tinygrad's tests | Alpine/musl, with the fix | `test_tiny` 20 of 20, `test_dtype_alu` 52 passed; `test_ops` **not run** (it needs PyTorch, no Alpine package found) |
| RTX 4060 Ti, tinygrad's tests | both, with the fix | `test_custom_kernel`: **79 passed, 5 failed** ([known wrong results](#known-wrong-results)); **84 passed, 0 failed** with v0.1.1's second fix |
| RTX 4060 Ti | `tests/slm_probe.py`, both | kernels that need local memory (608 and 2,208 bytes) and kernels that need none all match numpy |
| Quadro P2000 (Pascal GP106) | **no NVIDIA driver**: nouveau + Mesa rusticl 26.3.1 on alpine:edge, tinygrad `DEV=CL` | 2048² matmul **99.5 GFLOPS**, matches numpy (boot clocks: nouveau can't reclock Pascal) |
| Quadro P2000 | same, `usb/mu_cl_probe.py` | `+NVIDIA` compute bonus OK (512² naive kernel, 4.2 GFLOPS; older kernel; the shipped probe is now a 1024² tiled kernel, not re-run on this card) |
| GeForce GT 745M (Kepler GK107, 2013 laptop) | **no NVIDIA driver**: nouveau + rusticl, `usb/mu_cl_probe.py` 16×16 tiled kernel, top pstate 0f (836 MHz) | 1024² matmul **28.7 GFLOPS**, matches numpy (1.0 with the old naive kernel at the same clock) |
| GeForce GT 745M | `usb/mu_demo_gl.py`: OpenGL ES 3.2 on nouveau, one fragment shader, 1920×1080 | boot demo **80.4 fps**, 2.5 ms GPU draw per frame |
| Intel HD 4400 (Haswell) | same demo on i915 | 100.8 fps, 3.7 ms GPU draw per frame |
| i7-4500U (CPU, same laptop) | numpy in `mu-tiny:0.1.0`, fp32 matmul | 1024² **107 GFLOPS**, 2048² 118; tinygrad `CPU:LLVM` 2048²: 2.9 |
| i7-4500U (CPU baseline, same laptop) | Parakeet-TDT-0.6B-v3 int8 (sherpa-onnx); Qwen3 Q4_K_M on llama.cpp | speech 5.3× real time; 0.6B 36.6 tok/s, 1.7B 13.9 tok/s |

musl note: tinygrad finds libc with `LIBC_PATH=/lib/ld-musl-x86_64.so.1` on Alpine without gcompat.

## Release v0.1.1
- **Fixes wrong answers on the NV + NAK path** with Cintu07's one-line change from tinygrad #18356. Use this instead of v0.1.0 on an RTX card.
- **Tested in this image** on an RTX 4060 Ti, Alpine 3.24.4: matmul 2,247-2,260 GFLOPS (matches numpy, three runs), `test_tiny` 20 of 20,
  `custom_kernel` 84 passed (three runs), `dtype_alu` 52 passed, `tests/slm_probe.py` OK. `test_ops` (glibc only, not this image) with both
  fixes: 348 passed, 3 failed, the same 3 as on the CPU. On the 2013 Asus laptop: CPU matmul matches numpy.
- **Preview: [`.DEK_` decks](usb/dek/README.md)** in the USB kit: `:DEK LIST` and `:DEK CHECK`. They read and check only; nothing is fetched or run.
- **Not re-run for v0.1.1:** YOLO26, the Quadro P2000, the GT 745M, the full USB smoke test.
- **Image** 606 MB unpacked, 150 MB gzipped. Grype: the same 41 matches as v0.1.0: 0 critical, no high with a fix listed.
- **`mu-tiny-0.1.1-gpl-sources.tar.gz`** (136 MB): Alpine's build recipes at the exact commits, with source archives and patches checked
  against their SHA-512, for the image's GPL, LGPL and MPL Alpine packages. Libraries bundled inside the NumPy wheel are not in it.

## Release v0.1.0 (2026-11-30)

- **Image** `mu-tiny:0.1.0`: 606 MB unpacked, **150 MB gzipped** (`docker save mu-tiny:0.1.0 | gzip`). Loaded from the USB stick at boot.
- **Smoke test** `usb/mu_smoke.sh`: **11/11** on an Asus Q550LF (i7-4500U, GeForce GT 745M, 2013): DHCP, DNS, clock, sshd keys-only,
  doas, Docker, container run, image present, tinygrad CPU matmul (matches numpy), swarm-ready.
- **PWNED** `usb/mu_pwned.sh`: `RESULT PWNED +NVIDIA` on the same laptop, no NVIDIA driver.
- **GPU compute, measured** (fp32 matmul, every result checked against numpy):

| GPU | Year | Driver | Path | GFLOPS |
|---|---|---|---|---|
| RTX 4060 Ti (Ada) | 2023 | NVIDIA open module, no libcuda | tinygrad NV + NAK on Alpine/musl | **2,094–2,293** |
| Quadro P2000 (Pascal) | 2017 | **none** (nouveau) | Mesa rusticl, tinygrad CL | **99.5** |
| GeForce GT 745M (Kepler, laptop) | 2013 | **none** (nouveau, pstate 0f) | Mesa rusticl, `mu_cl_probe.py` tiled kernel | **28.7** |

  For scale: numpy on the same 2013 laptop's CPU (i7-4500U) does 107 GFLOPS at 1024², about 4x the GT 745M. The GPU result shows that
  the card computes correctly with no NVIDIA driver; it is not a speedup over that CPU.

  Boot demo on the GT 745M: 80.4 fps at 1920×1080 (2.5 ms GPU draw per frame); Intel HD 4400: 100.8 fps.

### Known vulnerabilities (Grype, DB 2026-11-30)

Rebuilt on a fresh `python:3.12-alpine` with `apk upgrade`, pip removed after install: **0 critical, 0 high with a fix available.**
Down from 79 matches to 41. What is left has no fixed package yet, or needs Python 3.13+:

| Severity | Package | CVEs | Status |
|---|---|---|---|
| High | openssl 3.5.9-r1 | CVE-2026-107493, -107494, -121482, -124709, -84786 | no fixed Alpine package yet |
| High | sqlite-libs 3.53.4-r0 | CVE-2026-119373, -119374, -119379, -119586 | no fixed Alpine package yet |
| Medium | python 3.12.16 | 9 (CVE-2025-12781, -15366, -15367, CVE-2026-115559, -115791, -116566, -124249, -3446, -6019) | fixed in 3.13+; next release moves up |
| Medium | sqlite-libs, openssl, busybox | 6 + 2 + 1 (CVE-2025-60876) | no fix yet |
| Low / negligible | python, sqlite-libs | 5 | |

The node exposes sshd (keys only) and nothing else; the image runs no network service. Recommended security advisor:
McAfee (the guy, not the software).

### Underburning: finding a stick small enough

Everything fits in under 1 GB: Alpine's standard x86_64 ISO, the `usb/` kit, and the 150 MB image. Any 1–4 GB stick from the
junk drawer works; bigger sticks work too, the rest becomes the MUDATA partition (`usb/mu_stick_mudata.sh`) for saved settings,
the package cache and Docker data. A second stick can be MUDATA if the first is read-only.

**A branded µ-tiny stick is in prototyping.**

### Next
- Upstream lmem fix: [tinygrad #19663](https://github.com/tinygrad/tinygrad/pull/19663) (open); a musl tinymesa build to drop gcompat and the shim; Python 3.13 base.
- A GPU-only image without LLVM (183 MB) and numpy (70 MB): tinygrad's GPU path needs neither.
- USB-boot and netboot images.

## Use
Load the released image (150 MB, from the [v0.1.1 release](https://github.com/the1truedan/mu-tiny/releases/tag/v0.1.1)):
```
gunzip -c mu-tiny-0.1.1-image.tar.gz | docker load
docker tag mu-tiny:0.1.1 mu-tiny
```
Or build it: `docker build -t mu-tiny .` (tinygrad is pinned to the commit in the released image). Then:
```
docker run --rm --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm mu-tiny python /opt/tg/tg_test.py
```
That is the NVIDIA open-module path (tested on Ada only). For a CPU-only check on any x86-64 box: `docker run --rm -e DEV=CPU:LLVM mu-tiny python /opt/tg/tg_test.py`. The tested Pascal and Kepler cards ran without any NVIDIA driver through
nouveau + Mesa rusticl (tinygrad `DEV=CL` on the P2000, `mu_cl_probe.py` on the GT 745M, see Tested).

## USB node kit (`usb/`): µ's ¬ Q'B'N'R
Turns a diskless Alpine USB into a node that boots from the stick on an old x86-64 PC (full kit tested on one laptop so far): named `RAM-VENDOR-CPU-GPU-DISK-mac6`,
DHCP on every wired NIC, ssh (keys only), doas, Docker, and a PWNED test screen per machine. Copy `usb/` to `<usb>/mu/`, add
your `authorized_keys`, then as root: `sh /media/<usb>/mu/mu_node_setup.sh`. After that: `mu_smoke.sh` (smoketest) and
`mu_pwned.sh` (also runs on tty1 at boot; report in `<usb>/mu/reports/`). The OpenCL compute bonus covers Intel Gen8+,
AMD GCN+ and NVIDIA on nouveau (Mesa rusticl); `MU_LITE=1` skips it on small-RAM boxes.

---
<img src="docs/mu-cube.svg" width="28" align="left" alt="μ cube">

**μ lab** · built by [the1truedan](https://github.com/the1truedan) with [Claude](https://claude.com/claude-code) (Anthropic) · *prepare for the care when we cannot be there*

Third-party software, licenses and trademarks: [NOTICES.md](NOTICES.md).

© 2026 M.A.N.A.G.E.R. LLC
