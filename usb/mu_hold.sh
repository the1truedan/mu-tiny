#!/bin/sh
# mu_hold.sh hold|release|stop: one picture on the panel at a time (Dan 12/10: "still background menu and overlay. can background
# blackout on game launches"). A game, bench or test sweep started over SSH, by a job or by the boot sweep used to draw over the DEK
# menu that was still running, and the panel showed both: the menu around and under the 4:3 game, the text launcher over it.
#   sh mu_hold.sh hold PID     stop every menu that is drawing (the DEK, the text launcher) unless it is an ancestor of PID (a menu that
#                              started this game is already waiting and not drawing), blank the panel to black. Prints "held" when this
#                              call took the screen, "nested" when another live hold has it (then release is a no-op for this caller).
#   sh mu_hold.sh release PID  only by the PID that printed "held": blank the panel, start again the menu that hold stopped.
#   sh mu_hold.sh stop         stop the menus and blank, no hold record (tools/mu_push.sh before it restarts the DEK).
# Menus are stopped by pid (pidof fsrvk; pkill -x missed fsrvk on the Inspiron, 12/10). State: /run/mu-hold (owner pid, what to restart).
M=$(cd "$(dirname "$0")" && pwd); S=/run/mu-hold; ME=${2:-$PPID}
ppid() { awk '/^PPid:/{print $2}' "/proc/$1/status" 2>/dev/null; }
above() {	# above P: P is the caller or one of its ancestors
	q=$ME; while [ -n "$q" ] && [ "$q" -gt 1 ]; do [ "$q" = "$1" ] && return 0; q=$(ppid "$q"); done; return 1; }
blank() {	# the whole frame buffer to black (stride x virtual height), so no old frame shows round a smaller game picture
	st=$(cat /sys/class/graphics/fb0/stride 2>/dev/null); vh=$(cut -d, -f2 /sys/class/graphics/fb0/virtual_size 2>/dev/null)
	[ -n "$st" ] && [ -n "$vh" ] && head -c $((st * vh)) /dev/zero > /dev/fb0 2>/dev/null
	printf '\033[2J\033[H\033[?25l' > /dev/tty1 2>/dev/null; }
menus() {	# stop the drawing menus; prints what was stopped: dek, text
	d=$(cat /tmp/mu_dek.pid 2>/dev/null); dek=
	for p in $(pidof fsrvk); do grep -q dekmenu "/proc/$p/cmdline" 2>/dev/null && ! above "$p" && dek=1; done
	if [ -n "$dek" ]; then
		[ -n "$d" ] && ! above "$d" && kill "$d" 2>/dev/null	# its trap ends the menu player and exits without the text launcher
		i=0; while [ $i -lt 6 ]; do k=; for p in $(pidof fsrvk); do grep -q dekmenu "/proc/$p/cmdline" 2>/dev/null && ! above "$p" && k="$k $p"; done
			[ -z "$k" ] && break; [ $i -ge 4 ] && kill -9 $k 2>/dev/null || kill $k 2>/dev/null; sleep .5; i=$((i + 1)); done
		echo dek; fi
	t=; for p in $(pgrep -f 'mu_menu\.py'); do [ "$p" = "$$" ] || above "$p" || { kill "$p" 2>/dev/null; t=1; }; done
	[ -n "$t" ] && echo text; }
case ${1:-} in
hold)
	if [ -f $S ] && o=$(head -1 $S) && [ -n "$o" ] && [ -d "/proc/$o" ]; then echo nested; exit 0; fi
	w=$(menus | tr '\n' ' '); printf '%s\n%s\n' "$ME" "$w" > $S; blank; echo held ;;
release)
	[ "$(head -1 $S 2>/dev/null)" = "$ME" ] || exit 0
	w=$(sed -n 2p $S); rm -f $S; blank
	case " $w " in *" dek "*) (cd "$M" && DEK_BOOT=0 setsid sh mu_dek.sh > /tmp/mu_dek.out 2>&1 < /dev/null &) ;;
	*" text "*) sh "$M/mu_screen.sh" text; (setsid python3 "$M/mu_menu.py" > /dev/null 2>&1 < /dev/null &) ;; esac ;;
stop) menus > /dev/null; rm -f $S; blank ;;
*) sed -n 2,10p "$0"; exit 1 ;;
esac
exit 0
