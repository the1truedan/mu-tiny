# PRIME on the Asus (Kepler renders, Intel HD 4400 drives the panel), Dan 12/02

Player: grokcode `prototypes/nvdriver_lab/fsr/prime.h`, `PRIME=1`. The Kepler copies each finished frame into a dma-buf that i915 scans out
(DRM XBGR8888, so no CPU colour swap, no /dev/fb0 copy). Memory type 1 (host-visible, coherent, cached; the card's only non-VRAM type).
No dmesg errors. Stats overlay is off in this mode.

NES (Nestopia), 1440x1080 on the 1920x1080 panel, uncapped, 600 frames, NvBoost=1 (915 MHz):

| Mode | Today's path (fb0) | PRIME |
|---|---|---|
| FSR 1 | 74.9 fps, 1% low 73.1, work 12.49 ms, CPU 7% | 89.0 fps, 1% low 87.1, work 11.23 ms, CPU 4% |
| FSR 3.1 | 29.2 fps, work 33.47 ms | 31.0 fps, work 32.27 ms |

Not yet checked by eye on the panel (colours, tearing: single buffer, no page flip yet).
