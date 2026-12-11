# GLES2 step 1: FSR 1 on the GPU of a no-Vulkan laptop (Dan 12/11)

Node: Latitude E6410, i5 M 460, Intel HD (Ironlake, ILK), Mesa GLES 2.0, offscreen (EGL on renderD128 + GBM).
Code: `usb/ext/gles2/fsr1_gles2.py` (moved into the kit 12/11) (EASU + RCAS as two GLSL ES 1.00 fragment passes, port of AMD ffx_fsr1.h 32-bit path).
Reference: fsrvk `fsr1` mode on lavapipe (llvmpipe Vulkan, same node, kit fsr/spv), same input frame:
fsrvk's analytic scene at t=5, 1280x720, dumped by its own `scene()` code built with Alpine musl g++ -O2.
Sharpness 0.2 stops, as fsrvk.

Two flavours of the header's bit-trick reciprocals (GLSL ES 1.00 has no bit casts):
- `PRX=1` emulates APrxLoRcp/APrxLoRsq/APrxMedRcp on the IEEE bit pattern with log2/exp2 (faithful).
- `PRX=0` uses exact 1/x and inversesqrt (faster).

## Pixels vs fsrvk on lavapipe, 1280x720 -> 1920x1080 (gate: SSIM >= 0.99)
| Stage | Flavour | SSIM (7x7 box, RGB mean) | PSNR dB | identical | within 2 | max | Gate |
|---|---|---|---|---|---|---|---|
| EASU | PRX=1 | 0.99999 | 74.97 | 99.39% | 100.000% | 11 | PASS |
| EASU | PRX=0 | 0.99901 | 53.47 | 65.80% | 98.589% | 17 | PASS |
| EASU+RCAS | PRX=1 | 0.99985 | 62.23 | 97.84% | 99.441% | 17 | PASS |
| EASU+RCAS | PRX=0 | 0.99358 | 45.19 | 23.26% | 76.054% | 27 | PASS |

## Time on the E6410 (median, glFinish after each pass)
| In -> out | GLES2 PRX=1 | GLES2 PRX=0 | fsrvk lavapipe (CPU) |
|---|---|---|---|
| 1280x720 -> 1920x1080 | 192.7 ms | 115.0 ms | 274.2 ms |
| 1280x720 -> 2560x1440 | n/a | n/a | 478.5 ms |
| 320x200 -> 1066x800 | 83.1 ms | 47.6 ms (21 fps) | n/a |
| 256x240 -> 1066x800 | 79.6 ms | 47.6 ms | n/a |
| 320x200 -> 1024x768 | 73.5 ms | 44.3 ms (22.6 fps) | n/a |
| 640x480 -> 1066x800 | 79.6 ms | 47.5 ms | n/a |

Cost follows output pixels, not input size. EASU is about 80% of it (12 nearest fetches and 12 taps per pixel on Gen5).

## What it means
- The Ironlake GPU now does FSR 1 and frees the CPU. PRX=0 is 2.4x faster than lavapipe at 1080p, and the CPU stays free for the emulator.
- It is not 60 fps: about 21 to 23 fps at the panel's 4:3 size. For step 3 (the player), use PRX=0 by default and test lower output sizes (800x600) or EASU-only. Keep PRX=1 for checks against fsrvk.
- Re-run: `PRX=0 python3 fsr1_gles2.py /dev/dri/renderD128 in.raw 320 200 1066 800 /tmp/out 40`

# GLES2 step 2: matmul on the GPU, checked against numpy (Dan 12/11)
Code: `usb/ext/gles2/glcompute.py`, job `sh mu_job.sh glcompute` (also in `gamut`), report `reports/<host>.glcompute.txt`,
read by mu_caps.py (`gpu_math.glcompute_gflops`, tool "gles matmul"), the home screen (MATMUL) and the MUSTAT race beacon.
- GLES3 chips: float RGBA32F render targets, 4 outputs per fragment, K in blocks of 64 texels with ping-pong partial sums.
- GLES 2.0-only chips (no float color buffer): one output per fragment, whole K in one loop, the float32 written as 4 exact bytes
  (sign+exponent, 24-bit mantissa) and decoded on the CPU; row bands of draws keep each draw short (Gen5 has no preemption).

| Node | GPU | Path | 256^3 | 1024^3 | max rel err vs numpy | numpy on its CPU, same run |
|---|---|---|---|---|---|---|
| Latitude E6410 | Ironlake HD (ILK) | packed RGBA8, GLES2 | 2.66 GFLOPS | 2.97 GFLOPS (723 ms) | 6.7e-06 | 20.4 GFLOPS |
| Inspiron 5555 | Radeon R5 Kabini (radeonsi) | float, GLES3 | 18.8 | 22.3 (96 ms) | 7.5e-07 | 34.6 |
| Asus Q550LF | GT 745M Kepler (nouveau NVE7) | float, GLES3 | 40.5 | 50.1 (43 ms) | 1.3e-06 | 110.6 |

- Every result is correct (gate: max error < 1e-4 of the largest value).
- The Kepler does 50 GFLOPS through GLES3, against 28.7 GFLOPS from OpenCL (rusticl, kit kernel) on the same card.
- The Ironlake matmul is fetch-bound (2 texture reads per 4 multiply-adds): 3 GFLOPS of its 17.9 GFLOPS shader peak, and below
  its own CPU. It still adds a second engine that runs while the CPU works. Next for it: 2 outputs per fragment in RG8+BA8 halves.

# GLES2 step 3: the GLES2 game player (Dan 12/11)
Code: `usb/ext/gles2/glplay.py` (libretro host after prototypes/carts/play.py): core -> GLES2 texture -> GPU scale -> read back ->
/dev/fb0, 4:3 centred; keys via evdev (joypad + libretro keyboard callback), SHUTDOWN, hold-ESC like fsrvk, ALSA sound pacing.
XRGB8888 frames go up as raw BGRX bytes; FSR 1's luma weights R and B equally, so the output comes back in the panel's BGRX order.
Wired in: `mu_dek.sh` (no Vulkan GPU -> the DEK menu through glplay at 50 fps; `MU_GLPLAY=0` keeps fsrvk on lavapipe) and
`mu_play.sh` (no Vulkan GPU -> emulator picks through glplay; core presets are not read by it yet). `GLPLAY_MODE=fsr|easu|sharp`.

E6410 (Ironlake), NES cart 256x240, 8 s each, ms per frame:
| Mode | Output | GPU | Copy out | Result |
|---|---|---|---|---|
| sharp (one-pass sharp bilinear, GPU) | 1066x800 | 3.4 | 11.5 | **60 fps, 1 late of 480** |
| sharp | 800x600 | 2.4 | 6.9 | 60 fps, 1 late |
| easu (FSR 1 without RCAS) | 800x600 | 24.9 | 6.9 | about 31 fps |
| fsr (EASU + RCAS) | 800x600 | 30.5 | 6.9 | about 27 fps |
| easu | 1066x800 | 43.2 | 11.2 | about 18 fps |
| fsr | 1066x800 | 53.0 | 11.2 | 15.3 fps |
| cpu nearest (numpy, no GPU) | 1066x800 | 33.4 (CPU) | 1.5 | 27.6 fps |

Full flow on the E6410 with sound: DEK menu 50.0 fps (GPU 3.2 ms, copy 11.4 ms, 0 late, 0 underruns), was 5 fps on lavapipe;
`mu_play.sh nes` pick 60.0 fps, 0 late, 0 underruns.

- Default is sharp: the Ironlake does FSR 1 correctly (step 1) but not at 60 fps. FSR modes stay selectable for slow-rate titles.
- The copy out (glReadPixels + framebuffer write, 11-12 ms at 1066x800) is now the biggest cost. Next: KMS scanout from a GBM
  surface (no read back), which also frees time for EASU.

# KMS scanout for the GLES2 player (Dan 12/11 "go")
Code: `usb/ext/gles2/kms.py`, used by glplay.py by default (`--kms 0` or `GLPLAY_KMS=0` = the old read back + fb0 copy).
Two GBM buffers (XBGR8888 to GL, the same memory to KMS as XRGB8888, so the player's B,G,R,X bytes reach the panel unchanged),
each an EGLImage texture + FBO on card0; a one-tap blit of the final pass at the 4:3 offset, then drmModePageFlip; console
framebuffer put back on exit. Any setup failure falls back to the fb0 copy with a "GLPLAY kms off (...)" line.

E6410 (Ironlake), NES cart 256x240 -> 1066x800, 4 s each, ms per frame ("copy out" = blit + flip wait with KMS):
| Mode | KMS | GPU | Copy out | fps |
|---|---|---|---|---|
| sharp | on | 4.5 | **3.2** | 59.5, 2 late |
| sharp | off | 4.7 | 12.0 | 55.7, 16 late |
| easu | on | 80.7 | 3.1 | 11.8 |
| easu | off | 81.1 | 11.4 | 10.7 |
| fsr | on | 98.7 | 3.1 | 9.7 |
| fsr | off | 99.3 | 11.4 | 8.9 |
DEK menu through mu_dek.sh with KMS: 50.0 fps, 0 late, 0 underruns, no fbguard incident; screen grab of the scanout buffer correct.

- KMS removes 8-9 ms a frame in every mode.
- The GPU times this run are about twice the step 3 table above (EASU 81 vs 43 ms, sharp 4.5 vs 3.4) in BOTH modes,
  so it is the chip's state that changed (likely the Ironlake's shared CPU/GPU power limit: IPS), not the code. Recheck cold.
- FSR 1 on the Ironlake is still far from 60 fps even with KMS; sharp stays the default there.

# glplay: presets, system dir, CRT, log interface (Dan 12/11)
- Core options: EMUOPT ("k=v;k=v": the title's own + presets/<title>.opt from mu_play.sh) answered through GET_VARIABLE; system
  dir = EMUSYS, as fsrvk. The end line says how many the core asked for ("options 1 of 2 used (prboom-resolution not asked ...)").
- GET_LOG_INTERFACE: prboom calls the log callback without checking, so it segfaulted in retro_load_game; now answered.
- crt mode: sharp + scanlines whose width follows brightness + slot mask, one GLES2 pass. mu_play.sh `crt` uses it on the GPU
  player (lavapipe used to drop CRT altogether). Burn-in and F7 degauss are fsrvk only.
- Dreamcast (flycast needs a GL core context) stays on fsrvk.

E6410 via mu_play.sh, 10 s each, KMS scanout, sound on:
| Title | Mode | fps | GPU ms | Notes |
|---|---|---|---|---|
| NES (Nestopia) | sharp | 60.0 | 4.5 | preset nestopia_nospritelimit used |
| NES | crt | 60.0 | 7.1 | 0 late |
| SNES (bsnes) | sharp | 60.0 | 4.7 | 1 underrun |
| Genesis (ClownMDEmu) | sharp | 60.0 | 8.3 | |
| Freedoom (prboom) | sharp | 59.5 | 7.9 | title screen correct |
| DOOM DOS (dosbox) | - | - | - | not tested: the E6410 has no /mnt/ai-data games share |
Freedoom's KEYS=fps keyboard layout (fsrvk) is not in glplay yet: it plays on the joypad keys.
