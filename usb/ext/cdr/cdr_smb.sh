#!/bin/sh
# cdr_smb.sh GAMEDIR [off|fsr1|fsr2|fsr3|fsr3mid|fsr3ag|fg|fgblend|fghalf] [seconds] (off = no upscale: the game at its own size, e.g. native): YOUR copy of a Windows game, packed as squashfs on the LAN share, played on this node's GPU.
# The image is mounted read-only straight off SMB3; a small RAM layer takes the game's writes (logs, settings), dropped at exit.
# 32-bit Wine box: no network, no capabilities, read-only root. Screen goes through the FSR player. Root (doas). Dan 12/02.
# GAMEDIR/game.conf sets: IMG (squashfs on the share), DIR, EXE, ARGS, SIZE, TITLE, BOXENV, optional prep() run in the game folder.
# Env: FILL=1 full panel instead of 4:3. MU_CDR_SHARE (default /mnt/ai-data/games/cdr), MEM (box memory cap, default 3g). Hold ESC 1 s to quit, F9 stats, F11 mute.
E=$(cd "$1" 2>/dev/null && pwd) || { echo "?FILE NOT FOUND  $1"; exit 1; }; C=$(cd "$(dirname "$0")" && pwd); M=$(cd "$C/../.." && pwd); K=$M/fsr
S=${MU_CDR_SHARE:-/mnt/ai-data/games/cdr}; mode=${2:-fsr1}; secs=${3:-86400}; R=/run/mu_cdr; T0=$(date +%s)
[ "$(id -u)" = 0 ] || { echo "?NOT OWNER  run with doas"; exit 1; }
DIR=.; ARGS=; SIZE=640x480; BOXENV=; . "$E/game.conf"; TITLE=${TITLE:-$IMG}
: ${CORE_HZ:=69.420}; export CORE_HZ   # PC games cap at 69.420 fps (Dan 12/04); a game.conf may set its own (Acer Crysis: 30). Consoles keep their real rate.
[ -z "${MU_CDR_SHARE:-}" ] && [ -f "/opt/games/cdr/$IMG" ] && [ -f /opt/games/cdr/wine-gl.sqsh ] && [ -f /opt/games/cdr/xkeys ] && S=/opt/games/cdr   # local SSD copy first: plays away from home (Dan 12/04 Spectrum demo)
grep -q " ${S%/games/cdr} " /proc/mounts || mount "${S%/games/cdr}" 2>/dev/null
[ -f "$S/$IMG" ] && [ -f "$S/wine-gl.sqsh" ] || { echo "?DEVICE NOT PRESENT  $S/$IMG (share not mounted?)"; exit 1; }
end() { [ -n "${OTHER:-}" ] && kill -CONT $OTHER 2>/dev/null; [ -n "${DEKRE:-}" ] && [ -z "${DEK_HOLD:-}" ] && (cd "$M" && DEK_BOOT=0 nohup sh mu_dek.sh >/dev/null 2>&1 </dev/null &); DEKRE=; docker logs mu_cdr > /tmp/mu_cdr.log 2>&1; docker rm -f mu_cdr >/dev/null 2>&1; for m in game lo root; do umount $R/$m 2>/dev/null; done; umount $R 2>/dev/null; rmdir $R 2>/dev/null; chvt 2 2>/dev/null; chvt 1 2>/dev/null; }
end; zomb() { for p in $(pidof fsrvk | tr " " "\n"); do grep -qa x11_libretro /proc/$p/cmdline 2>/dev/null && echo $p; done; }   # stale game players left by a killed run
for t in 1 2; do Z=$(zomb); [ -z "$Z" ] && break; echo "ZOMBIE players $Z: double-tap" >&2; kill -9 $Z 2>/dev/null; sleep 1; done; [ -n "$(zomb)" ] && { echo "ZOMBIE survived, not starting: a glitched test is no test (Dan 12/02)" >&2; exit 3; }
# Other players (Dan 12/02 "double game run again. do better."): a PAUSED player still holds its picture on the Intel display,
# so the DEK menu is shut down for real (its player killed), the µ cube shown until the game draws, and the menu started fresh at
# the end (DEK_HOLD=1: a batch keeps it down between runs and restarts it once). Any other player is paused as before.
DEKRE=; OTHER=; for p in $(pidof fsrvk); do if grep -qa dekmenu /proc/$p/cmdline 2>/dev/null; then DEKRE=1; else OTHER="$OTHER $p"; fi; done
[ -n "$DEKRE" ] && { kill -TERM $(cat /tmp/mu_dek.pid 2>/dev/null) 2>/dev/null; for p in $(pidof fsrvk); do grep -qa dekmenu /proc/$p/cmdline 2>/dev/null && { kill -TERM $p; kill -CONT $p; }; done; sleep 1; for p in $(pidof fsrvk); do grep -qa dekmenu /proc/$p/cmdline 2>/dev/null && kill -9 $p; done; }
[ -n "$OTHER" ] && kill -STOP $OTHER; { [ -n "$DEKRE" ] || [ -n "$OTHER" ]; } && [ -f "$M/mu_cube.fb" ] && [ "$(cat /sys/class/graphics/fb0/stride 2>/dev/null)" = 5504 ] && cat "$M/mu_cube.fb" > /dev/fb0 2>/dev/null   # the µ cube until the game draws
trap end EXIT; trap 'exit 130' INT TERM HUP; modprobe -q squashfs; modprobe -q loop; modprobe -q overlay
mkdir -p $R && mount -t tmpfs -o size=${RAMLAYER:-640m},mode=755 tmpfs $R && mkdir -p $R/root $R/lo $R/game $R/u/up $R/u/wk $R/x $R/bin && chmod 777 $R/x || exit 1
mount -t squashfs -o loop,ro,nodev,nosuid "$S/wine-gl.sqsh" $R/root && mount -t squashfs -o loop,ro,nodev,nosuid "$S/$IMG" $R/lo || { echo "?MOUNT"; exit 1; }
mount -t overlay overlay -o lowerdir=$R/lo,upperdir=$R/u/up,workdir=$R/u/wk $R/game || { echo "?MOUNT overlay"; exit 1; }
cp "$S/xgrab" "$S/xkeys" "$C/winegl" $R/bin/ && chmod 755 $R/bin/*; (cd "$R/game/$DIR" 2>/dev/null && command -v prep >/dev/null && prep)
G=$(ls /dev/dri/renderD* | head -1); A=$(awk -F: '$1=="audio"{print $3}' /etc/group)
V=""; for d in usr usr/lib:lib usr/bin:bin etc opt; do V="$V -v $R/root/${d%%:*}:/${d##*:}:ro"; done
V="$V -v $R/bin/winegl:/usr/local/bin/winegl:ro -v $R/bin/xgrab:/usr/local/bin/xgrab:ro -v $R/bin/xkeys:/usr/local/bin/xkeys:ro"
T1=$(date +%s); # Sound: Wine plays to ALSA "default", which is card 0, the HDMI out on the Acer. Point it at the first non-HDMI card
# (Acer: PCH = the speakers). ALSA_CARD overrides (Dan 12/02 "unmute").
AC=${ALSA_CARD:-$(awk '!/HDMI/ && /^ *[0-9]+ \[/ {gsub(/[][]/,"",$2); print $2; exit}' /proc/asound/cards 2>/dev/null)}
docker run -d --name mu_cdr --init -e ALSA_CARD=${AC:-0} --network none --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 512 --memory ${MEM:-3g} -u 0 --device $G $([ -d /dev/snd ] && echo "--device /dev/snd") --tmpfs /tmp:mode=1777,exec --shm-size 256m $V -v $R/x:/x -v $R/game:/game -e SIZE=$SIZE -e DIR="$DIR" -e EXE="$EXE" -e ARGS="$ARGS" $BOXENV --entrypoint /usr/local/bin/winegl alpine:latest >/dev/null || { echo "?BOX"; exit 1; }
printf %s $R/x > $R/c
if [ -n "${MU_GPU:-}" ]; then GPU=$MU_GPU; elif [ -d /sys/module/nouveau ] && grep -qs 0x10de /sys/class/drm/card*/device/vendor; then GPU=NVK; export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json; elif GPU=$(sh "$M/mu_vkcheck.sh" -g); then :; else GPU=llvmpipe; fi   # AMD RADV too (Inspiron 5555: "Intel" found no device, 12/10)
export LD_LIBRARY_PATH=$K SPV=$K/spv XDG_RUNTIME_DIR=/tmp FONT=$K/font8x8.bin TITLE UP=1 MUTE=1 ESCHOLD=1 WARM=1 CANVAS=$SIZE MUTECMD="amixer -q sset Master"
case $mode in off) export UP=0;; crt) export CRT=1;; fsr2) export UP=2;; fsr3) export UP=3;; fsr3ag) export UP=3 REACT=${REACT:-4};; fsr3mid) export UP=3 MID=${MID:-800x600};; fg) export UP=1 FGEN=fsr3 CORE_HZ=${CORE_HZ:-30};; fgblend) export UP=1 FGEN=blend CORE_HZ=${CORE_HZ:-30};; fghalf) export UP=1 FGEN=fsr3 FGDIV=${FGDIV:-2} CORE_HZ=${CORE_HZ:-30};; esac  # fsr2 = FSR 2.2 (lighter than 3.1); fsr3mid = FSR 3.1 only up to MID, FSR 1 the rest of the way (Dan 12/02 happy medium)
IFS=, read -r W H < /sys/class/graphics/fb0/virtual_size; [ $((H * 4 / 3)) -gt "$W" ] && H=$((W * 3 / 4)); W=$((H * 4 / 3 / 2 * 2)); [ -n "${FILL:-}" ] && { IFS=, read -r W H < /sys/class/graphics/fb0/virtual_size; W=$((W / 2 * 2)); }   # FILL=1: edge to edge on the panel (use a widescreen RES, e.g. 640x360) (Dan 12/02)
for i in $(seq 300); do [ -s $R/x/Xvfb_screen0 ] && break; sleep .1; done; T2=$(date +%s)
echo "LOAD|$TITLE|$mode|mount+box $((T1 - T0)) s|screen up $((T2 - T0)) s|from $S" | tee -a /tmp/mu_cdr_load.log; MUTE= sh "$M/mu_unmute.sh" 2>/dev/null
"$K/fsrvk" "$GPU" /tmp play "$M/ext/gta60/x11_libretro.so" $R/c "$W" "$H" "$secs" & FP=$!; ( docker wait mu_cdr >/dev/null 2>&1; sleep 2; kill $FP 2>/dev/null ) & WP=$!; wait $FP; kill $WP 2>/dev/null   # game quits -> player closes, menu comes back (Dan 12/02)
 echo "DRAWN|$TITLE|game frames/s per 5 s: $(cat $R/x/*.fps 2>/dev/null)"; cp $R/x/Xvfb_screen0 /tmp/mu_cdr_last.xwd 2>/dev/null; [ -f $R/game/Game.log ] && cp $R/game/Game.log /tmp/mu_cdr_game.log
