# Third-party software, licenses and trademarks

mu-tiny's own code is MIT (`LICENSE`). It runs on other people's work, listed here. Each project's own license controls.
Package licenses were read from the image's package records on 2026-11-30 (`mu-tiny:0.2.0` is the same image as the 0.1.1 build, ID `98c9d19861d7`).

## In the GPU image
| Software | License |
|---|---|
| [tinygrad](https://github.com/tinygrad/tinygrad) 0.14.0, commit `c7e030726`, two lines changed by `patch_nak.sh` | MIT |
| [tinymesa](https://github.com/tinygrad/tinymesa) 25.2.7.2, a small build of Mesa | no license declared in the wheel or repo; [Mesa](https://docs.mesa3d.org/license.html) is mostly MIT |
| NumPy 2.5.5 | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 |
| Python 3.12 | PSF License |
| LLVM 22 (`llvm22-libs`) | Apache-2.0 (as Alpine records it; upstream adds the LLVM exception) |
| musl | MIT |
| gcompat | NCSA |
| libgcc, libstdc++ (GCC 15) | GPL-2.0-or-later AND LGPL-2.1-or-later (as Alpine records it) |
| BusyBox, apk-tools, alpine-baselayout, scanelf | GPL-2.0-only |
| readline, gdbm | GPL-3.0-or-later |
| musl-obstack | GPL-2.0-or-later |
| keyutils-libs, libcom_err, xz-libs, libintl, libnsl | GPL/LGPL, some with other licenses |
| OpenSSL (libcrypto3, libssl3) | Apache-2.0 |
| ca-certificates | MPL-2.0 AND MIT |
| the rest of the Alpine base (zlib, zstd, ncurses, libffi, libxml2, krb5, sqlite, tzdata and others) | permissive or public domain |

Full list, from the image itself: `docker run --rm mu-tiny:0.2.0 sh -c "awk -F: '/^P:/{p=\$2}/^V:/{v=\$2}/^L:/{print p,v,\$2}' /lib/apk/db/installed"`.
Sources: `mu-tiny-0.2.0-gpl-sources.tar.gz`, on the same release page, has the recipes and source archives for the GPL, LGPL and MPL Alpine
packages. It does not cover libraries bundled inside the NumPy wheel. If something you need is missing, open an issue.

## Installed on the node by the USB kit (from Alpine's own repositories, not shipped here)
OpenSSH, doas, Docker, chrony, e2fsprogs, dnsmasq, pciutils, beep, kbd, Terminus Font, alsa-utils, Mesa (rusticl, NVK and other drivers),
vulkan-tools, an OpenCL loader, NumPy, and Alpine's linux-firmware packages. The firmware packages carry their vendors' own licenses;
none of that firmware is in this repository.

## nvdriver (0.3)
`nvidia_rs.ko` in the stick's modloop is built from [nvdriver](https://github.com/nvdriver/nvdriver) (MIT), a clean-room NVIDIA
kernel driver, with one mu-tiny change (32-bit DMA pages on boxes with more than ~2.8 GB RAM). `usb/nvrs/extract_gv100_firmware.py`
is nvdriver's own extractor (MIT), unchanged. Maxwell, Pascal and Volta chips still need NVIDIA's falcon firmware: mu-tiny does not
ship it. `usb/mu_nvrs.sh fw` fetches part of NVIDIA's public 580.178.04 driver package on the user's own machine (or uses a copy
the user provides), extracts the firmware there, and deletes the rest. It can read that package from the user's own LAN mirror
(`MU_NVRS_URL`) before NVIDIA's server: such a mirror holds only NVIDIA's unmodified .run with its license (NVIDIA Driver
License 1.1(c)/(d)), never slices or extracted firmware.

## Used for testing, not shipped
PyTorch, pytest, Hypothesis, Clang, Ultralytics YOLO26 (reference boxes; Ultralytics code and models have their own license, no model is
shipped), llama.cpp, sherpa-onnx, Grype.

## People
- Cintu07: the reorderable-load bug, [tinygrad #18356](https://github.com/tinygrad/tinygrad/pull/18356).
- The tinygrad, Mesa (NAK, rusticl, NVK), nouveau, Alpine, musl and LLVM developers.
- Built by the1truedan with Claude (Anthropic).

## Trademarks
NVIDIA, CUDA, GeForce, Quadro and RTX are trademarks of NVIDIA Corporation. Vulkan is a trademark of the Khronos Group Inc. OpenCL is a
trademark of Apple Inc. used by permission by Khronos. Docker is a trademark of Docker, Inc. Linux is the registered trademark of Linus
Torvalds. Intel, AMD, ASUS and other names belong to their owners. Names are used only to say what was tested.
mu-tiny is not affiliated with, sponsored by or endorsed by any of them. It contains no NVIDIA driver, firmware or CUDA library.
