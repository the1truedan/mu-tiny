# GLES2 step 1: FSR 1 on the GPU of a no-Vulkan laptop (Dan 12/11)

Node: Latitude E6410, i5 M 460, Intel HD (Ironlake, ILK), Mesa GLES 2.0, offscreen (EGL on renderD128 + GBM).
Code: `fsr1_gles2.py` (EASU + RCAS as two GLSL ES 1.00 fragment passes, port of AMD ffx_fsr1.h 32-bit path).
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
