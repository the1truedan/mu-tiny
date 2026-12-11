#!/bin/sh
# mu_dek.sh: the DEK on tty1 (Dan 12/02 "PWN IT c64 style"). The menu is a libretro core (dek/os/dekmenu.so) played by the
# FSR player, so its C64-size frame (384x272, 50 Hz) is upscaled by FSR 3.1. A pick writes /tmp/dek_choice; this loop runs it,
# then shows the menu again (DEK_MOUSE=1: C64 mouse in the menu only, never in games, Dan 12/03). First run plays the C64 boot with the sound and FSR tests. Hold ESC in the menu: the text launcher.
# Compute home first (Dan 12/11 "the starter image is just what can this system do, what is needed, and here it is on the network"):
# a boot run (DEK_BOOT unset) shows mu_home.py; ENTER there starts this script again with DEK_BOOT=1. dek_at_boot (file) skips it.
H0=$(cd "$(dirname "$0")" && pwd)
if [ -z "${DEK_BOOT:-}" ] && [ ! -e "$H0/dek_at_boot" ] && [ -f "$H0/mu_home.py" ]; then
	(setsid python3 -I "$H0/mu_lan.py" > /tmp/mu_lan.log 2>&1 < /dev/null &)
	sh "$H0/mu_screen.sh" game; (setsid python3 -I "$H0/mu_home.py" > /tmp/mu_home.log 2>&1 < /dev/null &); exit 0
fi
echo $$ > /tmp/mu_dek.pid   # restart: sh mu_hold.sh stop, then start this again (stops by pid; pkill -x missed fsrvk, 12/10)
M=$(cd "$(dirname "$0")" && pwd); K=$M/fsr; D=$M/dek/os; first=${DEK_BOOT:-1}
# no Vulkan GPU (older Intel such as Ironlake/Sandy Bridge, Dan 12/09 Latitude E6410): fsrvk has no GPU device.
# Dan 12/11 "push that little laptop": draw the DEK on the CPU instead (fsrvk llvmpipe device = lavapipe, 5 fps at 960x600), so old
# laptops get the same menu. deck_text_at_boot (file next to this script) or MU_DECK_CPU=0 keeps the text launcher; a CPU player
# that dies without a pick still lands on the text launcher (loop end below).
if ! sh "$M/mu_vkcheck.sh"; then
	{ [ -e "$M/deck_text_at_boot" ] || [ "${MU_DECK_CPU:-1}" = 0 ]; } && { sh "$M/mu_screen.sh" text; exec python3 "$M/mu_menu.py"; }
	MU_GPU=${MU_GPU:-llvmpipe}; DEK_FPS=${DEK_FPS:-5}; DEK_OUTRES=${DEK_OUTRES:-960x600}   # Dan 12/11 "5fps menu is ok": E6410 i5 M 460 30 fps 1280x720 = 90% CPU, 20 fps 960x600 = 85%
	# GLES2 player (ext/gles2/glplay.py, PLAN step 3, Dan 12/11 "turn on the gpu"): the menu on the GPU through GLES2 at the core's
	# own 50 fps (E6410 Ironlake: sharp scale 3.5 ms + copy 12 ms a frame) instead of 5 fps on the CPU. MU_GLPLAY=0 keeps the CPU player.
	[ "${MU_GLPLAY:-1}" = 1 ] && [ -f "$M/ext/gles2/glplay.py" ] && [ -e /dev/dri/renderD128 ] && { GLP=1; DEK_FPS=50; }
fi
if [ -n "${MU_GPU:-}" ]; then GPU=$MU_GPU; elif [ -d /sys/module/nouveau ] && grep -qs 0x10de /sys/class/drm/card*/device/vendor; then GPU=NVK; export VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json; else GPU=$(sh "$M/mu_vkcheck.sh" -g) || GPU=Intel; fi   # AMD RADV too (Inspiron 5555, 12/10)
# FSR 3.1 mid size: Intel Broadwell GT1 holds PAL 50 with 576x408 + FSR 1 (50.5 fps vs 43.9 at 768x544, 12/02); others 768x544
[ "$GPU" = Intel ] && MID=${DEK_MID:-576x408} || MID=${DEK_MID:-768x544}
# menu scaling (Dan 12/02: crisp C64 text, sharp FSR 1): DEK_UP=1 FSR 1 (default) | aug (Scale2x + FSR 1) | 3 (FSR 3.1 to MID, then FSR 1)
case ${DEK_UP:-1} in 3) UPV="UP=3 MID=$MID"; MODE="FSR 3.1 + FSR 1" ;; aug) UPV="UP=1 AUG=1"; MODE="SCALE2X + FSR 1" ;; *) UPV="UP=1"; MODE="FSR 1 (RCAS SHARP)" ;; esac
# crisp 8x8 console font (drdos8x8, Dan 12/02; has µ and ¬) instead of the kit font
FNT=/usr/share/consolefonts/drdos8x8.psfu.gz; [ -f "$FNT" ] && gzip -dc "$FNT" > /tmp/dek_font.psf 2>/dev/null
IFS=, read -r PW PH < /sys/class/graphics/fb0/virtual_size
# output keeps the 384:272 shape: FSR 3.1 to MID, then FSR 1 up to the panel height
OH=$PH; OW=$((OH * 384 / 272 / 2 * 2)); [ "$OW" -gt "$PW" ] && { OW=$PW; OH=$((OW * 272 / 384 / 2 * 2)); }
[ "${DEK_FILL:-1}" = 0 ] || { OW=$((PW / 2 * 2)); OH=$((PH / 2 * 2)); }   # fill the panel edge to edge, no side bars (Dan 12/02); DEK_FILL=0 keeps the C64 shape
# Dan 12/04 "320x200 -> 720p console menu - 69.420 fps fsr1": the menu draws its 320x200 screen with no C64 border, FSR 1 takes it to
# 1280x720, paced at 69.420 fps. DEK_RES=384x272 brings the border back; DEK_OUTRES=panel fills the panel; DEK_FPS=50 is the old C64 rate.
DEK_RES=${DEK_RES:-320x200}; DEK_FPS=${DEK_FPS:-69.420}; OUTR=${DEK_OUTRES:-1280x720}
[ "$OUTR" = panel ] || { OW=${OUTR%x*}; OH=${OUTR#*x}; [ "$OW" -gt "$PW" ] || [ "$OH" -gt "$PH" ] && { OW=$((PW / 2 * 2)); OH=$((PH / 2 * 2)); }; }
MODE="$MODE ${DEK_RES} > ${OW}X${OH} @ ${DEK_FPS}"
[ -n "${GLP:-}" ] && MODE="GLES2 $(echo "${GLPLAY_MODE:-sharp}" | tr a-z A-Z) ON THE GPU @ 50"
CARD=$(sed -n 's/^defaults.pcm.card //p' /etc/asound.conf 2>/dev/null); CARD=${CARD:-0}   # the card aplay really uses
AUD=$(aplay -l 2>/dev/null | grep -m1 "^card $CARD:" | sed 's/^card [0-9]*: //; s/, device.*//' | cut -c1-32 | tr a-z A-Z); [ -n "$AUD" ] || AUD="NO SOUND CARD FOUND"
aplay -l 2>/dev/null | grep -q "^card " && AUDC=1   # glplay: sound only when there is a card
CSS=$D/css/c64.dekcss:$D/css/hellfire.dekcss:$D/css/neoncity.dekcss:$D/css/augment.dekcss:$D/css/nanovisor.dekcss
sh "$M/mu_unmute.sh" 2>/dev/null
# LAN beacon for the menu's VHS tape + DANPARTY page (Dan 12/02): one tiny process, single-instance via /tmp/mu_lan.pid
(setsid python3 -I "$M/mu_lan.py" > /tmp/mu_lan.log 2>&1 < /dev/null &)
stopped=0; trap 'stopped=1; [ -n "$pp" ] && kill $pp 2>/dev/null' TERM INT HUP   # a stop ends the DEK cleanly: no text menu drawn over anything
# boot timer (Dan 12/02): on a real boot (first menu, uptime < 600 s) the player appends date, kernel uptime at its first frame, title
mkdir -p "$M/reports"; BLV=; [ "${first:-1}" != 0 ] && [ "$(cut -d. -f1 /proc/uptime)" -lt 600 ] && BLV="BOOTLOG=$M/reports/boot_$(hostname).tsv"
sh "$M/mu_screen.sh" game   # menu and games own the whole screen, no console text under them (Dan 12/06)
while :; do
	rm -f /tmp/dek_choice
	if [ -n "${GLP:-}" ]; then set -- python3 -I "$M/ext/gles2/glplay.py" "$D/dekmenu.so" "$D/menu.dek" --mode "${GLPLAY_MODE:-sharp}"; [ -n "${AUDC:-}" ] && set -- "$@" --sound default
	else set -- "$K/fsrvk" "$GPU" /tmp play "$D/dekmenu.so" "$D/menu.dek" "$OW" "$OH" 86400; fi
	env LD_LIBRARY_PATH=$K SPV=$K/spv XDG_RUNTIME_DIR=/tmp FONT=$K/font8x8.bin DEKHOME=$M DEKCSS=$CSS DEK_THEME=${DEK_THEME:-1} \
		DEK_BOOT=$first DEK_RES=$DEK_RES DEK_FPS=$DEK_FPS PACE_HZ=$DEK_FPS DEK_OUT="${OW}X${OH}" DEK_AUDIO="AUDIO: $AUD" $UPV DEK_FONT=/tmp/dek_font.psf DEK_MODE="$MODE" DEK_GPU="$GPU" NOSTATS=1 ESCHOLD=1 WARM=0 TITLE=DEK DEK_MOUSE=${DEK_MOUSE:-1} $BLV \
		"$@" > /tmp/dek_play.log 2>&1 &
	pp=$!; wait $pp; wait $pp 2>/dev/null; pp=
	[ $stopped = 1 ] && exit 0
	first=0; BLV=; c=$(cat /tmp/dek_choice 2>/dev/null)
	[ -n "$c" ] || break
	(cd "$M" && sh -c "$c") > /tmp/dek_last.log 2>&1
	chvt 2 2>/dev/null; chvt 1 2>/dev/null
done
[ $stopped = 1 ] && exit 0
sh "$M/mu_screen.sh" text; exec python3 "$M/mu_menu.py"   # only after a held ESC in the menu
