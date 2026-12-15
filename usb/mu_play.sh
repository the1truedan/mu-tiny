#!/bin/sh
# mu_play.sh nes|sms|genesis|snes|freedoom|doom1|doomdos [fsr1|aug|fsr3|crt|fg|fgblend|fghalf] [seconds]: play on the panel with the stats overlay. ESC quits (hold 1 s in Freedoom), F11 mutes, F9 or ` hides the stats (Chromebook: F8 mutes, F9/F10 volume, ` stats), CTRL+ALT+Q always quits.
M=$(cd "$(dirname "$0")" && pwd); K=$M/fsr; t=${1:-nes}; mode=${2:-aug}; s=${3:-86400}
[ "$t" = snes ] && [ -z "$2" ] && mode=fsr1   # SNES with Scale2x misses 60 at 1440x1080 on the GT 745M
export LD_LIBRARY_PATH=$K SPV=$K/spv XDG_RUNTIME_DIR=/tmp FONT=$K/font8x8.bin EMUSYS=$K/doom EMUOPT=prboom-resolution=320x200 TITLE="$(echo "$t" | tr a-z A-Z)" UP=1
# GPU: the NVIDIA card when nouveau drives one (Asus Kepler), else Intel (Acer Broadwell); MU_GPU overrides (name fragment)
if [ -n "${MU_GPU:-}" ]; then GPU=$MU_GPU; elif [ -d /sys/module/nouveau ] && grep -qs 0x10de /sys/class/drm/card*/device/vendor; then GPU=NVK; export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json; elif GPU=$(sh "$M/mu_vkcheck.sh" -g); then :; else GPU=llvmpipe; fi   # no Vulkan GPU (Ironlake E6410, 12/10): lavapipe on the CPU, not a crash
# auto-tune (Dan 12/02): no mode given -> the mode mu_tune.sh saved for this title on this node
if [ -z "${2:-}" ] && [ -z "${NOTUNE:-}" ]; then tm=$(awk -v t="$t" '$1 == t {print $2}' "$M/reports/tune_$(hostname).conf" 2>/dev/null | tail -1); [ -n "$tm" ] && mode=$tm; fi
# no mode and nothing tuned: DOOM titles start at native 320x200 -> FSR 1 to the panel (NATIVE_FSR1_RUNBOOK, Dan 12/03)
[ -z "${2:-}" ] && [ -z "${tm:-}" ] && case $t in freedoom|doom1|doomdos) mode=fsr1 ;; esac
[ "$mode" = crt ] && export CRT=1 && GLCRT=1;   # FSR 1 + scanlines, glow, slow burn-in that shows when idle, F7 degauss (Dan 12/04)
[ "$mode" = aug ] && export AUG=1; [ "$mode" = fsr3 ] && export UP=3; [ "$mode" = off ] && export UP=0
# fg / fgblend (Dan 12/15): FSR 1 to the panel plus one generated frame between each pair of real ones (fsrvk FGEN=fsr3|blend), shown
# at 2x the core rate. For sources under the panel rate (DOS Doom, Dreamcast on slow nodes); a 60 Hz core would ask for 120.
[ "$mode" = fg ] && export UP=1 FGEN=fsr3; [ "$mode" = fgblend ] && export UP=1 FGEN=blend; [ "$mode" = fghalf ] && export UP=1 FGEN=fsr3 FGDIV=${FGDIV:-3}   # fghalf: FSR 3.1 FG on a one-third-size copy, 60.0 fps on the GT 745M with PIPE (Dan 12/15; FGDIV=2 = old half size)
[ "$GPU" = llvmpipe ] && [ "$mode" != off ] && [ -z "${MU_CPU_FSR:-}" ] && { echo "CPU Vulkan (lavapipe): FSR off, 120-210 fps vs 14 with FSR 1 on the E6410 (12/10); MU_CPU_FSR=1 keeps it"; mode=off; unset AUG CRT; export UP=0; }
case $t in nes) c=emu/nestopia_libretro.so r=emu/MUTINY.NES ;; sms) c=emu/gearsystem_libretro.so r=emu/MUTINY.SMS ;; genesis) c=emu/clownmdemu_libretro.so r=emu/MUTINY.MD ;; snes) c=emu/bsnes_libretro.so r=emu/MUTINY.SFC ;; freedoom) c=doom/prboom_libretro.so r=doom/freedoom1.wad; export WARM=1 ESCHOLD=1 KEYS=fps ;; doom1) c=doom/prboom_libretro.so r=doom/doom1.wad; export WARM=1 ESCHOLD=1 KEYS=fps ;; doomdos) c=doom/dosbox_libretro.so r=${MU_DOS:-/mnt/ai-data/games/dos}/doom_sw.conf; export ESCHOLD=1 ;; dc) G=${MU_DC:-/mnt/ai-data/games/dc}; c=$G/flycast_libretro.so r=$(ls "$G"/thps2/*.cue | head -1); PK=$G/fsr; export LD_LIBRARY_PATH=$PK SPV=$PK/spv FONT=$PK/font8x8.bin EMUSYS=$G/sys EGL_PLATFORM=surfaceless EMUOPT=reicast_internal_resolution=${DC_RES:-640x480} WARM=0 ESCHOLD=1 ;; c64) G=${MU_C64:-/mnt/ai-data/games/c64}; c=$G/c64core_musl.so r=$G/FREDDY.PRG; export EMUSYS=$G/roms ESCHOLD=1 ;; *) echo "?FILE NOT FOUND"; exit 1 ;; esac   # c64: Frantic Freddie + the C64 core off the LAN share (Dan 12/06)
IFS=, read -r W H < /sys/class/graphics/fb0/virtual_size; [ $((H * 4 / 3)) -gt "$W" ] && H=$((W * 3 / 4)); W=${SIZE_W:-$((H * 4 / 3 / 2 * 2))}; H=${SIZE_H:-$H}
[ "$mode" = fsr3 ] && [ -z "$SIZE_W" ] && W=640 H=480
sh "$M/mu_unmute.sh"
# presets (Dan 12/02): presets/<title>.opt, one core option per line (key=value, # comments), checked against the core's
# own list (fsrvk OPTLIST=1); NOPRESET=1 skips it
P=$M/presets/$t.opt; if [ -z "${NOPRESET:-}" ] && [ -f "$P" ]; then o=$(sed -e 's/#.*//' -e 's/[[:space:]]*$//' "$P" | grep = | tr '\n' ';'); EMUOPT="$EMUOPT;${o%;}"; fi
case $r in /*) R=$r ;; *) R=$K/$r ;; esac  # absolute = off the SMB share (doomdos, c64)
case $c in /*) C=$c ;; *) C=$K/$c ;; esac
sh "$(dirname "$0")/mu_screen.sh" game   # whole screen to the game: no login text under it (Dan 12/06)
HOLD=$(sh "$M/mu_hold.sh" hold $$)   # a menu still drawing stops and the panel goes black first; it comes back after (Dan 12/10)
trap '[ "$HOLD" = held ] && sh "$M/mu_hold.sh" release $$' EXIT
trap '[ -n "$GP" ] && { kill $GP 2>/dev/null; wait $GP 2>/dev/null; }; exit 143' TERM INT HUP
# NONET=1, or a NONET file next to the game/disc: the player runs with no network at all (loopback only, unshare -n) for
# questionable ISOs. Game files on the SMB share still load: that mount belongs to the system, not the game (Dan 12/06).
[ -f "$(dirname "$R")/NONET" ] && NONET=1; [ "${NONET:-0}" = 1 ] && NO=1 && echo "NONET: player has no network"
# the player is a waited child so a stop of this script (timeout, the menu, a job) ends the game too: before, TERM ended only
# the shell and the game ran on with no parent (the Freedoom that "came back" after a kill on the Inspiron, 12/10)
# no Vulkan GPU (CPU lavapipe): the GLES2 player draws on the GPU instead (ext/gles2/glplay.py, Dan 12/11; E6410 NES 60 fps in sharp
# mode, KMS scanout). It reads EMUOPT (presets) and EMUSYS like fsrvk; crt mode -> its GLES2 CRT pass. MU_GLPLAY=0 keeps fsrvk
# on the CPU. GLPLAY_MODE=fsr|easu|sharp|crt. Dreamcast (flycast needs a GL core context) stays on fsrvk.
GLP=; [ "$GPU" = llvmpipe ] && [ "$t" != dc ] && [ "${MU_GLPLAY:-1}" = 1 ] && [ -f "$M/ext/gles2/glplay.py" ] && [ -e /dev/dri/renderD128 ] && GLP=1
aplay -l 2>/dev/null | grep -q "^card " && AUDC=1
GM=${GLPLAY_MODE:-sharp}; [ -n "${GLCRT:-}" ] && [ -z "${GLPLAY_MODE:-}" ] && GM=crt   # lavapipe drops CRT above; the GPU player keeps it
GP=; if [ -n "$GLP" ]; then ${NO:+unshare -n} python3 -I "$M/ext/gles2/glplay.py" "$C" "$R" --mode "$GM" --out "${W}x${H}" ${AUDC:+--sound default} --seconds "$s" & GP=$!
else ${NO:+unshare -n} "${PK:-$K}/fsrvk" "$GPU" /tmp play "$C" "$R" "$W" "$H" "$s" & GP=$!; fi; wait $GP; wait $GP 2>/dev/null; GP=; chvt 2 2>/dev/null; chvt 1 2>/dev/null
