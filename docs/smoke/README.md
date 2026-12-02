# DEK smoke tests, Acer CB 4G (Celeron 3205U, Broadwell HD GT1, Alpine disk install), 2026-12-02

## Attempt 1: everything through FSR 3.1 (`2026-12-02_dek_fsr31_font_attempt1/`)
Kept for the awful absurdity of it (Dan). 384x272 C64 frame -> FSR 3.1 768x544 -> FSR 1 1084x768, 44 fps.
Temporal FSR + the kit's 8x8 font with a fake bold = mud; the kit font also draws G like B (SEBA, BTA).

## v0.2 (on the Acer)
- Menu: FSR 1 (RCAS sharp) 384x272 -> 1084x768; drdos8x8 console font (Dan's pick), no bold.
- Low vision (Dan: near ADA): every text pair auto-fixed to >= 4.5:1 (WCAG AA), logged per theme; rows 1 px apart;
  glitches never touch text (border, stripes and the sprite box only).
- Boot (always C64): READY / LOAD"DEK",8,1 / LOADING stripes / RUN / sound test D B A C on the real default card
  (Acer: PCH ALC283 speakers via /etc/asound.conf card 1) / FSR test line + spinning µ cube.
- Menu render paths on the Acer (300 frames uncapped): FSR 3.1 768x544+FSR 1 43.9 fps; FSR 3.1 576x408+FSR 1 50.5;
  FSR 3.1 direct 41.2; FSR 1 only 100.3; FSR 3.1 2x only 51.8.
- `dek_v0.2_boot_c64_fsr1.png`, `dek_v0.2_menu_hellfire_fsr1.png`.
- `dek_v0.2_doom1_under_second_menu.png`: Dan picked DOOM SHAREWARE E1 from the DEK (Scale2x + FSR 1, 59.5 fps); the agent's
  restart then started a second menu over it (agent's slip, not Dan's). Restarts now go by /tmp/mu_dek.pid.
