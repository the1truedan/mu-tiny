# M.U.T.I.N.Y.

**Mothballed Units Turned Into Networked Yield** · *µ's ¬ Q'B'N'R* (µ's Not Kubernetes)

> **All ur moth-balled units belong to µs.** (Reads as "belong to us"; µs = microseconds.)

<sub>repo: mu-tiny</sub>

**GPU compute on Alpine Linux, with no libcuda.** µ-tiny is a small musl container and a USB kit. The kit makes an old x86-64 PC into a compute node.

![M.U.T.I.N.Y. on an old CRT](docs/mu-tiny-crt.svg)

## Status (v0.3.0 SUNBEAM Release, 2026-12-13)

| Part | State |
|---|---|
| Container image `mu-tiny:0.3.0` | **Released 2026-12-13**. **86 MB gzipped, 364 MB loaded**. SUNBEAM kernel search with launch-limit guard beats tinygrad's BEAM at reasonable budgets. All three NVIDIA paths (CUDA, PTX, NAK) run from one image. |
| Container image `mu-tiny:0.2.1` | Built 2026-12-12 (local Forgejo tag). 78 MB gzipped, 350 MB loaded. LLVM replaced by TCC for CPU side. |
| USB node kit (`usb/`) | Released with v0.2.0: DEK menu, P.H.O.N.E.M.E.S. screen wall, stick builder, µ power button. |
| Bootable stick image (`.img`) | Builder in the kit, no ready-made download. Passes VM tests. |

## v0.3.0 BREAKTHROUGHS

### SUNBEAM Kernel Search

- **SUNBEAM** (spiral kernel search + launch-limit guard) replaces tinygrad's BEAM
- Launch-budget guard prevents runaway searches
- PTX on RTX 4060 Ti: **8,867 GFLOPS** (40% of ~22.1 TFLOPS peak)
- NAK beats CUDA on gpt2-medium: **+35%** over proprietary drivers

### Test Results

| Hardware | Path | Result |
|---|---|---|
| RTX 4060 Ti (Ada, 2023) | PTX (no libcuda) | **8,867 GFLOPS** / 152.3 tok/s |
| RTX 4060 Ti (Ada, 2023) | NAK (fully open) | 7,226 GFLOPS / **144.7** tok/s |
| Quadro P2000 (Pascal, 2017) | PTX SUNBEAM v5 | 8,912 GFLOPS (warm search) |

All results match numpy exactly. See [v0.3.0 results](docs/results/v0.3.0.md).

## History

### Recent Breakthroughs (v0.3.0, Dec 13-16, 2026)

- **SUNBEAM kernel search** introduced: beats tinygrad's BEAM at reasonable budgets
- **v0.2.2 fixes carried forward**: Cintu07/tinygrad #18356 memory reorder fix
- **gpt2 tokens/s test** baked in for production validation
- **All NVIDIA paths unified**: CUDA, PTX, NAK from one image

### v0.2.2 (Dec 12, deprecated by v0.3.0)

- First public release of SUNBEAM
- All three NVIDIA paths run from one image
- Carried forward v0.1.1's wrong-results fix

### v0.2.0 (Dec 6)

- Fixes **wrong results** on NV + NAK path (found late 2026)
- Cause found first by [Cintu07](https://github.com/Cintu07) in tinygrad #18356
- Added: DEK menu, P.H.O.N.E.M.E.S. screen wall, stick builder

### v0.1.1 (unreleased, fixed into v0.2.0)

- Wrong answers on NV + NAK path: five of tinygrad's tests failed, all pass with Cintu07's fix

### v0.1.0 (Nov 30, 2026)

- Initial release
- GPU compute on Alpine via tinygrad's NV + NAK backend
- USB node kit for diskless boot-from-USB nodes

## Use

```bash
# Load v0.3.0 image
gunzip -c mu-tiny-0.3.0-image.tar.gz | docker load
docker tag mu-tiny:0.3.0 mu-tiny

# GPU test (NVIDIA Ada)
docker run --rm --device /dev/nvidia0 --device /dev/nvidiactl \
  --device /dev/nvidia-uvm mu-tiny python /opt/tg/tg_test.py

# CPU test (any x86-64)
docker run --rm -e DEV=CPU:LLVM mu-tiny python /opt/tg/tg_test.py
```

## USB node kit

1. Copy `usb/` to `<usb>/mu/`
2. Add your `authorized_keys`
3. Run `sh /media/<usb>/mu/mu_node_setup.sh`
4. Run `mu_smoke.sh` and `mu_pwned.sh` for tests

## History & Releases

- [v0.3.0 release](https://github.com/the1truedan/mu-tiny/releases/tag/v0.3.0): SUNBEAM kernel search, detailed benchmarks
- [v0.2.2 release](https://github.com/the1truedan/mu-tiny/releases/tag/v0.2.2): deprecated, superseded by v0.3.0
- [v0.2.0 release](https://github.com/the1truedan/mu-tiny/releases/tag/v0.2.0): fixes wrong results, adds kit features
- [Changelog](CHANGELOG.md): full history of all releases

---

**µ lab** · built by [the1truedan](https://github.com/the1truedan) with Claude (Anthropic)  
*prepare for the care when we cannot be there*  

© 2026 M.A.N.A.G.E.R. LLC
