# M.U.T.I.N.Y.

**Mothballed Units Turned Into Networked Yield** · *µ's ¬ Q'B'N'R* (µ's Not Kubernetes)

> **All ur moth-balled units belong to µs.** (Reads as "belong to us"; µs = microseconds.)

<sub>repo: mu-tiny</sub>

**GPU compute on Alpine Linux, with no libcuda.** µ-tiny is a small musl container and a USB kit. The kit makes an old x86-64 PC into a compute node.

![M.U.T.I.N.Y. on an old CRT](docs/mu-tiny-crt.svg)

## Status

| Part | State |
|---|---|
| Container image `mu-tiny:0.2.1` | Built 2026-12-12 (local Forgejo tag, not yet on GitHub releases). **78 MB gzipped, 350 MB loaded** (0.2.0: 150 / 609). LLVM (183 MB) replaced by a 0.4 MB TCC for tinygrad's CPU side; NAK never needed it. Same results: 4060 Ti NAK 2,261 GFLOPS, CPU:TCC matmul matches numpy. |
| Container image `mu-tiny:0.2.0` | Released 2026-12-06. 150 MB gzipped. **Fixes the wrong results of v0.1.0** on the NV + NAK path ([details](docs/HISTORY_v0.1.1_README.md#known-wrong-results)). |
| USB node kit (`usb/`) | Released. New in v0.2.0: DEK menu, P.H.O.N.E.M.E.S. screen wall, stick builder, µ power button, camera/mic off at boot. Tested on the Acer C740 and the Asus Q550LF. |
| Bootable stick image (`.img`) | Builder in the kit (`mu_build_img`), no ready-made download yet. Passes a two-boot VM test (12/05). First real-hardware boot (Asus, 12/06) got no network address; under investigation. |
| U.H., the assembly core | Not in this repository. Test version on one Celeron only. |

## Tested

All results agree with numpy or with the reference tool.

| Hardware | Path | Result |
|---|---|---|
| RTX 4060 Ti (Ada, 2023) | NVIDIA open kernel module only. tinygrad NV + Mesa NAK on Alpine. | Matmul 2,094–2,293 GFLOPS. YOLO26l 39–40 ms per frame. `test_custom_kernel` 84 of 84. |
| Quadro P2000 (Pascal, 2017) | No NVIDIA driver. nouveau + Mesa rusticl, tinygrad `DEV=CL`. | Matmul 99.5 GFLOPS. |
| GeForce GT 745M (Kepler, 2013 laptop) | No NVIDIA driver. nouveau + rusticl, `usb/mu_cl_probe.py`. | Matmul 28.7 GFLOPS. |
| i7-4500U CPU (same laptop) | numpy | Matmul 107 GFLOPS. |
| Acer C740 Chromebook (Celeron 3205U, 4 GB) | Crysis (Wine), 640×480 Low → FSR 1 | 34–46 fps most of the time ([log](docs/bench/)). |
| Same Chromebook | DOOM / NES / Genesis → 960×720 | 150 fps raw; locked 60 with FSR 1. |
| Asus Q550LF (i7-4500U + GT 745M) | Crysis 800×600 → 1440×1080 FSR 1 | 52 fps, 1% low 45. |

The P2000 and GT 745M compute results are from v0.1.0. They were not done again for v0.2.0. Games are not included: bring your own copies.

## Use

1. Get the image from the [v0.2.0 release](https://github.com/the1truedan/mu-tiny/releases/tag/v0.2.0), then load it:
   ```
   gunzip -c mu-tiny-0.2.0-image.tar.gz | docker load
   docker tag mu-tiny:0.2.0 mu-tiny
   ```
   To build it yourself: `docker build -t mu-tiny .`
2. Run the GPU test (NVIDIA open kernel module, Ada only):
   ```
   docker run --rm --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm mu-tiny python /opt/tg/tg_test.py
   ```
3. Run the CPU test on any x86-64 computer:
   ```
   docker run --rm -e DEV=CPU:LLVM mu-tiny python /opt/tg/tg_test.py
   ```

## USB node kit

The kit makes a diskless Alpine USB stick into a node. The node gets a name from its hardware, DHCP on each wired port, ssh (keys only), doas and Docker.

1. Copy `usb/` to `<usb>/mu/`.
2. Add your `authorized_keys`.
3. As root, run `sh /media/<usb>/mu/mu_node_setup.sh`.
4. Run `mu_smoke.sh` (smoke test) and `mu_pwned.sh` (hardware report). Reports go to `<usb>/mu/reports/`.

Everything fits in less than 1 GB. A 1–4 GB stick is sufficient.

## History

The full notes of the public releases stay as they were:

- [v0.1.1 notes](docs/HISTORY_v0.1.1_README.md) (built 2026-11-30, first published inside v0.2.0): the correction for wrong results on the NV + NAK path, and the test record.
- [Known wrong results in v0.1.0](docs/HISTORY_v0.1.1_README.md#known-wrong-results): cause, correction and credit to Cintu07 ([tinygrad #18356](https://github.com/tinygrad/tinygrad/pull/18356)).
- Known vulnerabilities: the Grype scan of each image is in its release notes.
- [v0.1.0 release](https://github.com/the1truedan/mu-tiny/releases/tag/v0.1.0) and [v0.2.0 release](https://github.com/the1truedan/mu-tiny/releases/tag/v0.2.0): images and GPL sources.
- [Boot demo](docs/mu-tiny-demo.mp4): rendered on the GT 745M with no NVIDIA driver.
- [Bench logs](docs/bench/): the raw measurements.

## Sources and licenses

µ-tiny's own code is MIT (`LICENSE`). Third-party software, licenses and trademarks are in [NOTICES.md](NOTICES.md).

---
<img src="docs/mu-cube.svg" width="28" align="left" alt="μ cube">

**μ lab** · built by [the1truedan](https://github.com/the1truedan) with [Claude](https://claude.com/claude-code) (Anthropic) · *prepare for the care when we cannot be there*

© 2026 M.A.N.A.G.E.R. LLC
