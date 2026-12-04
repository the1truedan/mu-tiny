#!/bin/sh
# mu_tune.sh [title ...]: auto-tune (Dan 12/02). Per title, play ~3 s paced at the title's own rate on the panel, in quality order
# aug (Scale2x + FSR 1) > fsr1 > off, and keep the first mode with at most 1% late frames. (An uncapped 150-frame 1% low was
# tried first: it is one frame's worth of noise and wrongly dropped FSR 1 to off on the Acer.)
# FSR 3.1 upscaling is left out for carts: no motion data, smears sprites, 37-43 fps on the Acer/Kepler (12/02 Freddie gauntlet).
# Writes <kit>/reports/tune_<host>.conf ("title mode fps late% target"); mu_play.sh uses it when no mode is given.
# Stops the DEK menu while probing and restarts it after. Env: TF=240 frames per probe, SKIP=60 warm-up frames not judged (the first second held SMS and
# Genesis over 1% on the Acer, while the 900-frame bench held 60), LATE=1 (max % late), FORCE=1.
M=$(cd "$(dirname "$0")" && pwd); R=$M/reports; mkdir -p "$R"; C=$R/tune_$(hostname).conf; N=$C.new
TITLES=${*:-nes sms genesis snes freedoom doom1 doomdos}
dek=0; for p in $(pidof fsrvk); do if grep -q dekmenu /proc/$p/cmdline 2>/dev/null; then dek=1; elif [ -z "${FORCE:-}" ]; then echo "BUSY: a game is on screen (pid $p); FORCE=1 to override"; exit 2; fi; done
[ $dek = 1 ] && { kill "$(cat /tmp/mu_dek.pid 2>/dev/null)" 2>/dev/null; sleep 2; }
echo "# mu_tune $(date +%FT%T) $(hostname): title mode fps late% target (paced, max ${LATE:-1}% late)" > "$N"
for t in $TITLES; do
	pick=; best=
	for m in aug fsr1 off; do
		l=$(FRAMES=${TF:-240} LATESKIP=${SKIP:-60} MUTE=1 NOSTATS=1 NOTUNE=1 timeout 120 sh "$M/mu_play.sh" "$t" "$m" 60 2>&1 | grep -a '^PLAY|' | tail -1)
		[ -n "$l" ] || { echo "$t $m: no run (missing content?)"; continue; }
		fps=$(echo "$l" | sed -n 's/.*|fps \([0-9.]*\)|.*/\1/p'); low=$(echo "$l" | sed -n 's/.*|late \([0-9]*\)\/\([0-9]*\)|.*/\1 \2/p' | awk '{printf "%.1f", $2 ? 100*$1/$2 : 100}'); tg=$(echo "$l" | sed -n 's/.*|target \([0-9.]*\)|.*/\1/p')
		echo "$t $m: fps $fps late ${low}% target $tg"
		[ -z "$best" ] && best="$m $fps $low $tg"
		if awk -v f="$fps" -v l="$low" -v g="$tg" -v h="${LATE:-1}" 'BEGIN{exit !(l <= h && f >= g*0.98)}'; then pick="$m $fps $low $tg"; break; fi
		# FSR 1 floor (Dan 12/03, docs/NATIVE_FSR1_RUNBOOK.md): native res -> FSR 1 stays the mode while it keeps the rate;
		# a few late frames alone never drop a title to off (12/02 this put DOS DOOM on the Acer at off)
		if [ "$m" = fsr1 ] && awk -v f="$fps" -v g="$tg" 'BEGIN{exit !(f >= g*0.98)}'; then pick="$m $fps $low $tg"; break; fi
	done
	[ -n "$pick" ] || pick=$best   # nothing held: keep the best-looking mode that ran, flagged by its numbers
	[ -n "$pick" ] && echo "$t $pick" >> "$N" && echo "=> $t $(echo $pick | cut -d' ' -f1)"
done
mv "$N" "$C"; echo "saved $C"
[ $dek = 1 ] && (cd "$M" && DEK_BOOT=0 nohup sh mu_dek.sh > /tmp/mu_dek.out 2>&1 < /dev/null &)
exit 0
