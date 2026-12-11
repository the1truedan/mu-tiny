# GLES2 path: turn on the GPU on no-Vulkan laptops (Dan 12/11)

"build the GLES2 path, turn on the gpu, claude. ALL UR mothballed units belong to µs."
"5fps menu is ok. the menu animation is less important than the compute potential (and fsr on old games)."

Who needs it: Intel Ironlake / Sandy Bridge and older, AMD TeraScale (HD 2000-6000), NVIDIA pre-Kepler.
All have OpenGL (GLES2 through Mesa: crocus, r600, nouveau) and no Vulkan GPU device. Today they run the DEK and
games on lavapipe (CPU), with FSR off (~15 fps with it on). Test box: Latitude E6410 (Ironlake, i5 M 460, 3 GB),
192.168.1.222 on 12/11 (DHCP; find it by the mu_lan beacon or `ssh dtm@<ip> hostname` = 3G-DELL-460-...).

## Measured so far
- GLES2 fragment-shader math on Ironlake: 17.9 GFLOPS, matches numpy (mu_caps / igpu add-on, 12/10-11).
- EGL on a render node + GBM, no window system: prototypes/carts/gpu.py in grokcode (exact vs numpy on HD 4400, GT 745M).
- No OpenCL (Mesa compute is Gen7+), no Vulkan (Gen5 lacks compute dispatch, barriers, SLM; ext/hasvk16/LEGACY_LLAMA_LAYERS.md).

## Steps (each one testable on its own)
1. **FSR 1 in GLES2, offscreen.** Port EASU + RCAS (fsr/spv sources) to GLES2 fragment shaders. Check against fsrvk on
   lavapipe for the same input frame (SSIM >= 0.99) and time it on the E6410. Done = numbers in ext/gles2/RESULTS.md.
2. **GLES2 compute jobs.** Matmul / elementwise as render-to-texture (RGBA32F where the driver has OES_texture_float,
   else packed RGBA8). Wire as `mu_job.sh glcompute` and report GFLOPS + correctness, so the beacon's READY nodes can take it.
3. **GLES2 player.** libretro core -> GLES2 texture -> FSR 1 -> KMS scanout (GBM surface + drmModeSetCrtc / page flip),
   same env and keys as fsrvk play. mu_dek.sh: no Vulkan GPU but GLES2 works -> this player instead of lavapipe.
4. **mu_vkcheck sibling (mu_glcheck.sh):** per boot, cached in /run/mu-gl, so the menu/games pick GPU-GL over CPU-Vulkan.

## Step 1 DONE 12/11: ext/gles2/RESULTS.md (fsr1_gles2.py; SSIM 0.99985 vs fsrvk, 720p->1080p 115 ms GPU vs 274 ms lavapipe, 320x200->1066x800 47.6 ms)

## Step 2 DONE 12/11: usb/ext/gles2/glcompute.py + job glcompute (E6410 2.97, Inspiron 22.3, Asus 50.1 GFLOPS 1024^3, all checked vs numpy)

## Step 3 DONE 12/11: usb/ext/gles2/glplay.py, wired into mu_dek.sh + mu_play.sh (E6410: DEK menu 50 fps, NES 60 fps on the GPU, sharp mode; FSR 1 there is 15-31 fps)

## KMS scanout DONE 12/11: usb/ext/gles2/kms.py (GBM scanout buffers + page flip, no read back): copy out 11-12 ms -> 3 ms on the E6410

## State on 12/11 (mu-tiny 1a1173f, pushed to Forgejo)
- mu_dek.sh: no Vulkan GPU -> DEK on CPU (llvmpipe) at 5 fps, 960x600; deck_text_at_boot keeps text.
- Menus show uptime and mu nodes READY for compute jobs (MUTINY2 beacon).
