# r600 (TeraScale 2) OpenCL through rusticl: three driver fixes (2026-12-14)

Card: Dell 3668 add-in Radeon HD 7570 OEM (Turks, 1002:675d), Alpine 3.24, Mesa 26.1.6, kernel 6.18.67.
Before: every OpenCL `__global` store silently dropped (enqueue/finish/read all 0), so matmul "GFLOPS" were impossible numbers.
Method: sentinel buffers, one variable per probe, then a command-stream dump (`cs_dump.so` LD_PRELOAD on DRM_IOCTL_RADEON_CS,
decoded by `cs_parse.py`) diffed against a GL SSBO store that worked.

| # | Bug | Evidence | Patch |
|---|---|---|---|
| 1 | RAT0 (global pool) colorbuffer never emitted for NIR kernels; CB_TARGET_MASK 0 | CL dispatch: no CB_COLOR0_* writes, mask 0x0; GL: all set, mask 0xf. Up to 25.1 only the native (clover) path ran `compute_setup_cbs`; 25.2 removed that path | `rat0_emit.patch` (evergreen_compute.c) |
| 2 | VTX1 (global pool reads) vertex buffer never emitted for NIR kernels | `load_global` returned zeros; `cs_vertex_buffer_state` atom only emitted in the removed native branch | in `rat0_emit.patch` |
| 3 | Constant buffer at a non-256-aligned offset truncated | 2nd launch in a process: kernel inputs at 0x180 (fetch resource) but ALU_CONST_CACHE_LS_0 = 0x1 (256 B units), stale pointer, stores 64 B off or lost | `cb_align.patch` (r600_state_common.c: realign into the upload stream) |
| 4 | `load_global` fetched only component x | float4 copy matched exactly 1/4 | `load_global_vec.patch` (sfn_shader.cpp, same pattern as the SSBO load) |

After (patched libRusticlOpenCL, sha256 bfda2714...; system Mesa untouched, run with OCL_ICD_VENDORS=<empty dir> OCL_ICD_FILENAMES=<lib>):
all store/load/address probes correct across launches in one process; copy 64 to 2M items correct; 0 GPU lockups.

| cl_ladder rung | Result |
|---|---|
| copy 32 MB | 17.7 GB/s OK |
| fma_chain (ALU peak) | 347.8 GFLOPS OK (paper peak 624) |
| mmf4 1024 (float4, 4 cols/item) | 24.3 GFLOPS OK |
| mm1d / mm2d 1024 | 10.7 / 10.5 OK |
| mmt8 1024 (8x8 local tiles) | 8.2 OK |
| mm2d 16x16 groups | -54: per-kernel max work-group is 128 |

Same card, GL paths (stock Mesa): tiled SSBO compute 16x4 = 64 invocations 50.1 GFLOPS at 2048 (correct); texture path 40.8.
Still open on r600: compute groups of 128+ invocations lose shared-memory coherence (256: other groups' data shows up).

Not upstreamed: Dan's call. Patches are against mesa-26.1.6; main has the same code (checked 12/14).
Build: Tower `/mnt/ai-data/work/mesa_r600_rat/` (alpine:3.24 container, 8 GB cap, `-Dgallium-drivers=r600 -Dgallium-rusticl=true`).
