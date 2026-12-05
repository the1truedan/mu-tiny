# M.U.T.I.N.Y. v0.2.0 — the Christmas drop 🎄

**Mothballed Units Turned Into Networked Yield** · *µ's ¬ Q'B'N'R*

*The µ is coming from inside the server.*

## ⚠️ Replace v0.1.0: it computes wrong answers on RTX
v0.1.0 gives wrong results in some kernels on the NVIDIA open-module path (tinygrad NV + Mesa NAK). v0.2.0's image carries the fix: Cintu07's one-line change from [tinygrad #18356](https://github.com/tinygrad/tinygrad/pull/18356), plus a local-memory fix (`patch_nak.sh`). Tested in this exact image on an RTX 4060 Ti, Alpine: `custom_kernel` 84 passed, three runs of three (v0.1.0: 5 failed); matmul 2,247–2,260 GFLOPS, matches numpy. This is the image built as v0.1.1 on 2026-11-30, which was never published on its own. Notes: `docs/HISTORY_v0.1.1_README.md`.

## Highlights
- **Crysis on a Chromebook:** Acer C740 (Celeron 3205U, 4 GB), 640×480 Low → FSR 1, 34–46 fps most of the time. Logs: `docs/bench/`.
- **DEK menu:** C64-style launcher, 320×200 → 1280×720 FSR 1 at 69.420 fps; C64 mouse arrow (`DEK_MOUSE=1`); PWNED live meter page; DANPARTY node page.
- **P.H.O.N.E.M.E.S.:** nodes phone home their screens, view only (`:47475`, kmsgrab + VA-API), on a 9-window wall with GPU dials and node stats.
- **Stick kit:** `mu_build_img` stick image builder (boot + MUDATA, fits 4 GB); MU-USER exFAT partition at first boot; key-only ssh on image sticks.
- **mubye:** µ power button sequence.
- **mu_stats:** node-exporter + RAPL watts at every boot.
- **CRT mode** in the PC runner; native res → FSR 1 to the panel is the default.
- **Safety:** flash limit and one screen writer (no seizure-risk flashing); camera + mic off at boot (hold C, tap M).
- **Look:** mu wallpaper, MuTiny KDE colors, µ PETSCII login banner (`mu-fetch`), Atkinson Hyperlegible for low vision.

## Known issues
- `mu_build_img`: on a VM, the second boot fails to mount MUDATA. Real hardware sticks are fine in tests so far.
- DOS DOOM is not native FSR 1 yet (DOSBox path).
- P2000 and GT 745M compute numbers are from v0.1.0, not re-run.

## Get it
```
gunzip -c mu-tiny-0.2.0-image.tar.gz | docker load
docker tag mu-tiny:0.2.0 mu-tiny
```
Check `SHA256SUMS`. MIT license; third-party notices in `NOTICES.md`. No games included.

Merry Christmas, from M.U.T.I.N.Y., via Dan the Man Adams (c/o J.C. + C.C.)
