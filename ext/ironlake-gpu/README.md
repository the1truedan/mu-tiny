# Ironlake (Gen5, Latitude E6410, GPU 0x0046): toward GPU compute, layer by layer (Dan 12/11: "disaggregate, mate")

Dan's hunch: a Vulkan driver is possible for this GPU "with a little nudge and sleuth ... by goin lower".

## Layers, checked against Mesa 26.1.6 source and on the Latitude
| # | Layer | Gen5 | Evidence |
|---|---|---|---|
| 1 | i915 kernel, GEM, execbuffer | works | crocus GL; GLES2 ALU 17.9 GFLOPS checked vs numpy; execbuffer = 0 (strace, latva8.sh) |
| 2 | Shader compiler (VS/FS) | exists | elk covers Gen4+ |
| 3 | Raw memory access from shaders | in hardware | elk_eu_defines.h: Gen4/5 DWORD_SCATTERED_READ/WRITE |
| 4 | Compute dispatch | media pipeline only | elk_fs.cpp run_cs asserts ver >= 7; no GPGPU walker on Gen5. Media pipeline proven: i965 H.264 decode (deblock kernels via MEDIA_OBJECT) SSIM 1.000 vs CPU |
| 5 | Workgroup barrier | Gen7+ | elk_eu_emit.c barrier asserts ver >= 7 |
| 6 | Shared local memory | none | arrived with Gen7 |
| 7 | Vulkan state code | gfx7/7.5/8 only | hasvk meson.build; crocus has Gen4/5 genX state to copy from |
| 8 | llama.cpp needs | compute + 16-bit storage + shared memory | all of 4-6 |

Ceiling: GLES2 17.9 GFLOPS vs CPU numpy 27 GFLOPS; text generation is memory-bound on shared DDR3.

## Zero-frame dig (i965 VA-API 2.4.1 / master fd727a4, Alpine edge, kernel on the stick)
- Upload/download NV12 and I420: exact. H.264 decode on GPU: SSIM 1.000. Same-size "scale" and procamp: correct, but
  the debug build shows they never dispatch a kernel (plain copy).
- Every post-processing call that dispatches an EU kernel writes nothing (dst reads exactly 0, not even the black
  clear): scale_vaapi all modes, NV12<->I420. Forced modules (MUFORCE, i965_mudbg.patch): PP_NV12_LOAD_SAVE_N12 (1),
  PP_NV12_SCALING (5), PP_NV12_AVS (6) all 0 at 320->160. init status 0, batch flushed, execbuffer returns 0, no GPU
  hang, no error state.
- So: the pp batch runs but its writes never land; H.264's deblock kernels' writes do. Next: decode both batches
  (aubinator / intel_error_decode or a dump hook in intel_batchbuffer_flush) and diff pp vs ILDB state: URB/VFE
  setup, SURFACE_STATE for the destination, binding table, render-cache flush after MEDIA_OBJECT.
