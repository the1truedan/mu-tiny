# Native resolution → FSR 1: the default for every µ-tiny title

Set 12/01 and 12/03: FSR 1 only, to 1080p or 720p, starting from the native frame (320x200 -> 1080p).

## The rule

1. **Render at the title's own resolution.** NES 256×240, DOOM / Freedoom 320×200, SNES and Genesis at their native modes. Don't ask the emulator to upscale itself.
2. **Upscale with FSR 1 (EASU + RCAS sharpen) straight to the panel.** That means 1080p output on 1080 screens (NUC, Asus at 1440×1080 in 4:3), and 1024×768 on the Acer's 1366×768 panel.
3. **Fall back only when FSR 1 can't keep the frame rate** (below 98% of the title's own rate). Below that, use `off`.
   - A few late frames don't count as failing. On 12/02 that rule put DOS DOOM on the Acer at `off`.
4. **Above FSR 1, `aug` (Scale2x + FSR 1) is optional.** Use it only where the auto-tune shows it holds.
   - FSR 3.1 upscaling is never the default for carts: no motion data, smeared sprites, and only 27–43 fps on the Kepler and the Acer.

## Where it lives

| Piece | What it does |
|---|---|
| `usb/mu_play.sh` | Default `UP=1` (FSR 1). Output size comes from the panel (4:3, centred). Reads the per-node choice from `reports/tune_<host>.conf`. |
| `usb/mu_tune.sh` | Tries `aug`, then `fsr1`, then `off`. The FSR 1 floor (12/03) keeps `fsr1` whenever its fps is at least 98% of the target, whatever the late-frame count. |
| `reports/tune_<host>.conf` | One line per title: `title mode fps late% target`. Edit a line by hand to force a mode. Keep a `.bak_*` copy of the old file. |

## Evidence

| Node | Title | Path | Result | Source |
|---|---|---|---|---|
| Asus GT 745M | Freedoom | 320×200 → 1440×1080 FSR 1 | 60.0 fps, low1 59.8, 0/360 late, GPU 9.9 ms | `grokcode/prototypes/nvdriver_lab/fsr/playchart_gt745m_2026-12-01.log` |
| Asus GT 745M | NES | 256×240 → 1440×1080 FSR 1 | 60.0 fps, 0/360 late | same |
| Asus GT 745M | Freedoom | 320×200 → 1440×1080 FSR 3.1 | 27.0 fps, every frame late | same |
| Acer CB 4G (Celeron 3205U, HD GT1) | DOOM 1 / Freedoom (PrBoom) | 320×200 → 1024×768 FSR 1 | 60.0 paced, 87 fps unpaced | `docs/bench/dek_bench_acer-cb-4g.tsv` |
| Acer CB 4G | DOS DOOM (DOSBox) | **not native yet:** FSR 1 got 640×480 → 768 | Seen 12/03. The DOSBox core's S3 card line-doubles 320×200 before FSR 1 sees it. Open, untested: core option `dosbox_machine_type=vgaonly` / `dosbox_scaler=none`. Tests stopped 12/03 (gaming is for the gaming community). | seen on screen, 12/03 |

## Checking a node

```
sh mu_tune.sh doomdos          # on the node, menu up, no game running; rewrites that title's line
cat reports/tune_$(hostname).conf
```

If a title shows `off`, re-run it with this script. If it still shows `off`, FSR 1 really missed 98% of the rate there. Fix the emulator's own load (for DOSBox, the CPU cycles), not the upscaler.
