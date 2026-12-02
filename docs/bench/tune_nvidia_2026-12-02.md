# Auto-tune warm-up skip, NVIDIA player, presets (Dan 12/02)

## Auto-tune with warm-up skip (Asus GT 745M, nouveau, 1440x1080, paced, first 60 frames not judged)

```
nes aug: fps 60.0 late 0.0% target 60.00
=> nes aug
sms aug: fps 59.9 late 0.0% target 59.92
=> sms aug
genesis aug: fps 59.9 late 6.7% target 59.94
genesis fsr1: fps 59.9 late 0.0% target 59.94
=> genesis fsr1
snes aug: fps 57.4 late 99.4% target 60.10
snes fsr1: fps 60.1 late 2.2% target 60.10
snes off: fps 60.1 late 0.0% target 60.10
=> snes off
freedoom aug: fps 60.0 late 0.0% target 60.00
=> freedoom aug
doom1 aug: no run (missing content?)
doom1 fsr1: no run (missing content?)
doom1 off: no run (missing content?)
doomdos aug: no run (missing content?)
doomdos fsr1: no run (missing content?)
doomdos off: no run (missing content?)
```

## NVIDIA driver player (glibc, debian:trixie image fsr-deb-build:2 on Tower), Frantic Freddie 392x272 -> 960x720, uncapped

Host readback memory was uncached on NVIDIA (~65-87 ms a frame). Picking a HOST_CACHED type fixed it; no change on nouveau.

| Card | FSR 1 before -> after | FSR 3.1 before -> after | FSR 3.1 frame gen |
|---|---|---|---|
| P2000 (NVIDIA 580) | 14.3 -> 180.4 fps | 12.9 -> 125.5 fps | 0.87 ms |
| RTX 4060 Ti (NVIDIA 595) | 11.2 -> 277.4 fps | 10.9 -> 246.3 fps | 0.22 ms |

Asus nouveau, old vs new player: NES FSR 1 72.9 vs 72.2 fps, SNES 62.9 vs 64.0 (noise).

Container needs `--runtime=nvidia -e NVIDIA_DRIVER_CAPABILITIES=graphics,compute,utility` and libx11-6/libxext6 for libGLX_nvidia.

## Presets

`usb/presets/<title>.opt`, values checked against each core's own list (`OPTLIST=1`, saved in core_options_2026-12-02.txt).
