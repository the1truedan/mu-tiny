DRAFT (not filed). Target: https://gitlab.freedesktop.org/mesa/mesa/-/issues/new, label r600, rusticl.

# r600/evergreen: rusticl `__global` stores are dropped and loads return 0 (RAT0/VTX1 never emitted for NIR kernels), plus two follow-on bugs

## System
- GPU: Radeon HD 7570 OEM (TURKS, 1002:675d), Evergreen/NI family, `radeon` kernel driver
- Mesa 26.1.6 (distro package and a local build of the same tag), LLVM 22.1.3, kernel 6.18.67, x86_64, musl
- `RUSTICL_ENABLE=r600`
- The same code is present on main as of 2026-12-14 (`evergreen_compute.c`, `r600_state_common.c`, `sfn_shader.cpp`).

## Symptom
Every OpenCL kernel completes with `CL_SUCCESS` (enqueue, finish, read), but no `__global` store reaches memory.
Test: a 64 KB buffer pre-filled with a sentinel (-7.0); kernel `if (get_global_id(0) == 0) c[0] = 42.0f;` with 64 work-items.
After the read, all 16384 values are still -7.0. A kernel that stores only a constant (`c[i] = 5.0f`) behaves the same.
GL compute on the same card, writing through an SSBO, works.

## Cause (command-stream capture)
I captured the `DRM_IOCTL_RADEON_CS` submissions with an LD_PRELOAD shim and decoded the PM4 packets.
At `DISPATCH_DIRECT`, the OpenCL launch has `CB_TARGET_MASK = 0x0` and writes no `CB_COLOR0_*` register at all.
The GL SSBO launch has `CB_TARGET_MASK = 0xf` and a full `CB_COLOR0_BASE..DIM` set with relocations.

`evergreen_set_global_binding()` → `evergreen_set_rat()` fills `framebuffer.state.cbufs[0]`, `b.framebuffer.cbufs[0]`
and `compute_cb_target_mask` for the global pool (RAT0), and `evergreen_cs_set_vertex_buffer()` marks VTX1
(`cs_vertex_buffer_state`) dirty. In 25.1, only the non-TGSI/non-NIR (native) branch of `compute_emit_cs()` emitted
these (`compute_setup_cbs()` and the `cs_vertex_buffer_state` atom). 25.2 removed that branch. NIR kernels, which is
what rusticl produces, never emit RAT0 or VTX1, and `compute_cb_target_mask` is written but never read.

## Bugs found and patches (each tested on the card above)
1. **RAT0 colorbuffer + mask not emitted for NIR kernels.** Patch: emit `CB_COLOR0..7` for `framebuffer.state.nr_cbufs`
   in `compute_emit_cs()` (the 25.1 `compute_setup_cbs()` loop, adapted to `struct r600_cb_surface`) and OR
   `compute_cb_target_mask` into the `CB_TARGET_MASK` value. After this, stores land.
2. **VTX1 (global reads) not emitted for NIR kernels.** `emit_load_global()` fetches from buffer 1. Patch: emit
   `cs_vertex_buffer_state` when dirty. Before: `c[i] = a[i]` gave 0.0 everywhere; after: correct.
3. **Constant buffer at a non-256-byte-aligned offset is truncated.** rusticl passes kernel inputs as a hardware buffer;
   on the second launch in a process its offset was 0x180, while `ALU_CONST_CACHE_LS_0` (256-byte units) was set to
   0x1. The kernel read a stale pointer: stores landed 64 bytes off, or not at all. Patch in `r600_set_constant_buffer()`:
   if `buffer_offset & 0xff`, read the range and re-upload it through `stream_uploader` with 256-byte alignment.
4. **`emit_load_global()` fetches only component x** (`{0,7,7,7}`, `fmt_32`, mfc 4). A `float4` copy matched exactly 1/4
   of the values. Patch: use the load's component count, with the same formats/swizzles as the SSBO load path.

Patches attached: `rat0_emit.patch` (1+2), `cb_align.patch` (3), `load_global_vec.patch` (4), as plain diffs against
mesa-26.1.6. Happy to turn them into an MR if the approach is right; patch 3 in particular may be better fixed in
rusticl or with a GPU copy.

## Results with all four patches (same card)
- Store/load/address probes: all correct, including several launches in one process; 1-D grids of 64 to 2,097,152 items correct.
- float4 copy, 32 MB: 17.7 GB/s.
- FMA chain (1M items x 2048 FLOPs, no memory traffic): 347.8 GFLOPS, results match the CPU reference.
- Naive matmul 1024: 10.5–12.2 GFLOPS; float4 matmul 1024: 24.3 GFLOPS; 8x8 local-memory tiled: 8.2 GFLOPS (all correct).
- No GPU lockups in any patched run. (Before the patches, one 2M-item copy run repeated 6 times caused a ring 0 lockup and a reset.)

## Separate, not fixed here
GL compute shared memory with workgroups larger than one wavefront: with 128 invocations, write-barrier-read of
`shared` needs `memoryBarrierShared()` to be correct; a tiled SSBO matmul is wrong at 128 but correct at 64.
With 256 invocations the reads return other workgroups' values. Glad to file this as its own issue.
