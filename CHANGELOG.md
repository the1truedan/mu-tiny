# M.U.T.I.N.Y. Changelog

## [v0.3.0] - 2026-12-13 (SUNBEAM Release)

### Added
- **SUNBEAM kernel search** (spiral + launch-limit guard) now replaces tinygrad's BEAM whenever `BEAM` is set.
- All NVIDIA paths (CUDA, PTX, NAK) run from one image.
- gpt2 tokens/s test baked in for production workloads.

### Changed
- PTX path on RTX 4060 Ti reaches **8,867 GFLOPS** (40% of ~22.1 TFLOPS peak).
- NAK beats CUDA on tok/s: **144.7 vs 114.4** (+27%).

### Security
- Grype scan: **0 critical**, 1 high (sqlite-libs, no fix yet).

## [v0.2.2] - 2026-12-12 (deprecated)

First public release of SUNBEAM. Superseded by v0.3.0 which carries all fixes plus improvements.

## [v0.2.0] - 2026-12-06

Fixes wrong results on NV + NAK path. Adds menu, screen wall, stick builder.
