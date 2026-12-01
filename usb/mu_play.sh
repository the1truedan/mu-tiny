#!/bin/sh
# mu_play.sh nes|sms|genesis|snes|freedoom [fsr1|aug|fsr3] [seconds]: play on the panel with the stats overlay. ESC quits (hold 1 s in Freedoom), F11 mutes, F9 hides the stats, CTRL+ALT+Q always quits.
M=$(cd "$(dirname "$0")" && pwd); K=$M/fsr; t=${1:-nes}; mode=${2:-aug}; s=${3:-86400}
[ "$t" = snes ] && [ -z "$2" ] && mode=fsr1   # SNES with Scale2x misses 60 at 1440x1080 on the GT 745M
export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json LD_LIBRARY_PATH=$K SPV=$K/spv XDG_RUNTIME_DIR=/tmp FONT=$K/font8x8.bin EMUSYS=$K/doom EMUOPT=prboom-resolution=320x200 TITLE="$(echo "$t" | tr a-z A-Z)" UP=1
[ "$mode" = aug ] && export AUG=1; [ "$mode" = fsr3 ] && export UP=3
case $t in nes) c=emu/nestopia_libretro.so r=emu/MUTINY.NES ;; sms) c=emu/gearsystem_libretro.so r=emu/MUTINY.SMS ;; genesis) c=emu/clownmdemu_libretro.so r=emu/MUTINY.MD ;; snes) c=emu/bsnes_libretro.so r=emu/MUTINY.SFC ;; freedoom) c=doom/prboom_libretro.so r=doom/freedoom1.wad; export WARM=1 ESCHOLD=1 KEYS=fps ;; *) echo "?FILE NOT FOUND"; exit 1 ;; esac
IFS=, read -r W H < /sys/class/graphics/fb0/virtual_size; [ $((H * 4 / 3)) -gt "$W" ] && H=$((W * 3 / 4)); W=${SIZE_W:-$((H * 4 / 3 / 2 * 2))}; H=${SIZE_H:-$H}
[ "$mode" = fsr3 ] && [ -z "$SIZE_W" ] && W=640 H=480
sh "$M/mu_unmute.sh"
"$K/fsrvk" NVK /tmp play "$K/$c" "$K/$r" "$W" "$H" "$s"; chvt 2 2>/dev/null; chvt 1 2>/dev/null
