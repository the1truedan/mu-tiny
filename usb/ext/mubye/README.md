# ext/mubye: the µ power button sequence (Dan 12/03)
Press the power button on a µ node:
1. **Glitch freeze**: the DEK menu (or the game) is SIGSTOPped mid-frame and stays frozen behind.
2. **Solitaire fill**: µ boxes cascade and bounce, leaving trails, until the screen is ~98% yellow; each new box starts in the biggest uncovered spot, physics 2.2x, cap 15 s.
3. **Psychedelic melt**: Doom-style column melt that bleeds into rainbow colour, with a SID "bleep".
4. **GPU wave**: a GLES2 shader on the DRM render node waves the whole screen, hue spinning, fading out, with a "blop".
5. **Blackout** with a "bloop", then **power cycle** (reboot).
- Silent with headphones in (ALSA "Headphone Jack" on). Second press during the show: power off at once. Any error: reboot anyway.
- Hook: `boot.sh` (run at boot by `/etc/local.d/mu-ext.start`) points busybox acpid's `/etc/acpi/PWRF/00000080` at `mu_bye.py`.
  `MU_BYE=0` puts plain `poweroff` back. Test without rebooting: `doas python3 -I mu_bye.py --test` (resumes the menu after).
- Acer 12/03 19:5x: fill 43 boxes 96.5% in 40 s, melt ~3 s on CPU, GPU wave 39 fps (Intel Broadwell GT1).
- Asus (diskless): files are on mudata and the hook is live now, but `/etc/local.d/mu-ext.start` only survives a reboot after
  `doas lbu commit`, which asks for the apkovl password (DEFAULT_CIPHER=aes-256-cbc): Dan runs it live. The Acer is a disk install: kept.
