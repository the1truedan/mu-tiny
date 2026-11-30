# M.U.T.I.N.Y.

**Mothballed Units Turned Into Networked Yield** · *µ's ¬ Q'B'N'R* (µ's Not Kubernetes)

<sub>repo: mu-tiny</sub>

**GPU compute on Alpine, no libcuda.** A small musl container (runs on Docker; GPU compute via tinygrad, MIT) that runs GPU compute and YOLO26 on NVIDIA Ampere / Ada /
Blackwell cards through tinygrad's own NVIDIA driver path, with only the NVIDIA open kernel module on the host.

![M.U.T.I.N.Y. on an old CRT](docs/mu-tiny-crt.svg)

## Boot demo

[![M.U.T.I.N.Y. boot demo, rendered on a 2013 GeForce GT 745M with no NVIDIA driver](docs/mu-tiny-demo-poster.png)](docs/mu-tiny-demo.mp4)

Rendered on the GPU (OpenGL ES on nouveau, no X, no NVIDIA driver) by `usb/mu_demo_gl.py`: ray-traced CD-R, ray-marched µ cube,
copper bars and a sine scroller, dithered to a 16-colour palette, with an original SID-style tune. Press **SHIFT+D** on a booted node.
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
- A one-line tinygrad fix (`patch_nak.sh`): NAK kernels use no local memory, so tinygrad asked for a 0-byte buffer
  ("alloc size must be positive, getting 0"). The patch sets a 2 MB minimum.
- Only `--device /dev/nvidia0 /dev/nvidiactl /dev/nvidia-uvm`: no nvidia container runtime, no libcuda.
- `DEV="NV:NAK;CPU:LLVM"`: GPU kernels through NAK, the few CPU-side kernels through the same libLLVM, so no clang in the image.
- Tested on an RTX 4060 Ti (Ada), driver 595: 2048x2048 matmul 2,094-2,293 GFLOPS (matches numpy); YOLO26l ONNX at
  640x384 about 39-40 ms per frame, boxes within 0.1 px of ultralytics. Image 601 MB, models mounted at run time.

## Tested
| Card | Path | Result |
|---|---|---|
| RTX 4060 Ti (Ada) | NVIDIA open module 595, tinygrad NV + NAK | 2048² matmul 2,250-2,285 GFLOPS (matches numpy), YOLO26l 39-40 ms/frame |
| Quadro P2000 (Pascal GP106) | **no NVIDIA driver**: nouveau + Mesa rusticl 26.3.1 on alpine:edge, tinygrad `DEV=CL` | 2048² matmul **99.5 GFLOPS**, matches numpy (boot clocks: nouveau can't reclock Pascal) |
| Quadro P2000 | same, `usb/mu_cl_probe.py` | `+NVIDIA` compute bonus OK (512² naive kernel, 4.2 GFLOPS; re-run with the tiled kernel pending) |
| GeForce GT 745M (Kepler GK107, 2013 laptop) | **no NVIDIA driver**: nouveau + rusticl, `usb/mu_cl_probe.py` 16×16 tiled kernel, top pstate 0f (836 MHz) | 1024² matmul **28.7 GFLOPS**, matches numpy (1.0 with the old naive kernel at the same clock) |
| GeForce GT 745M | `usb/mu_demo_gl.py`: OpenGL ES 3.2 on nouveau, one fragment shader, 1920×1080 | boot demo **80.4 fps**, 2.5 ms GPU draw per frame |
| Intel HD 4400 (Haswell) | same demo on i915 | 100.8 fps, 3.7 ms GPU draw per frame |
| i7-4500U (CPU baseline, same laptop) | Parakeet-TDT-0.6B-v3 int8 (sherpa-onnx); Qwen3 Q4_K_M on llama.cpp | speech 5.3× real time; 0.6B 36.6 tok/s, 1.7B 13.9 tok/s |

musl note: tinygrad finds libc with `LIBC_PATH=/lib/ld-musl-x86_64.so.1` on Alpine without gcompat.

## Release
- 2026-11-29: first working build and test (`tests/`).
- Next: send the lmem fix upstream; drop llvm-libs (about 260 MB) once tinygrad loads LLVM only when needed; a musl
  tinymesa build to drop gcompat and the shim; USB-boot and netboot images.

## Use
```
docker build -t mu-tiny .
docker run --rm --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm mu-tiny python /opt/tg/tg_test.py
```
Pascal and older cards (e.g. P2000, P40) are not supported by this path; use NVIDIA's driver in a glibc image.

## USB node kit (`usb/`): µ's ¬ Q'B'N'R
Turns a diskless Alpine USB into a node that boots from the stick on any old PC: named `RAM-VENDOR-CPU-GPU-DISK-mac6`,
DHCP on every wired NIC, ssh (keys only), doas, Docker, and a PWNED test screen per machine. Copy `usb/` to `<usb>/mu/`, add
your `authorized_keys`, then as root: `sh /media/<usb>/mu/mu_node_setup.sh`. After that: `mu_smoke.sh` (smoketest) and
`mu_pwned.sh` (also runs on tty1 at boot; report in `<usb>/mu/reports/`). The OpenCL compute bonus covers Intel Gen8+,
AMD GCN+ and NVIDIA on nouveau (Mesa rusticl); `MU_LITE=1` skips it on small-RAM boxes.

---
<img src="docs/mu-cube.svg" width="28" align="left" alt="μ cube">

**μ lab** · built by [the1truedan](https://github.com/the1truedan) with [Claude](https://claude.com/claude-code) (Anthropic) · *prepare for the care when we cannot be there*

© 2026 M.A.N.A.G.E.R. LLC
