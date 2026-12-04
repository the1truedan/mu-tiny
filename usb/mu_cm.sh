#!/bin/sh
# mu_cm.sh: C M ("see 'em", Dan 12/04): the node's camera + mic switch. Root (mu_keyd hold-C-tap-M, or the menu line).
#   mu_cm.sh on|off|toggle|status|boot|say WHAT   (boot = off without the voice, run by the boot hook; say = play perv_WHAT.wav loud)
# OFF (the boot state): camera driver unloaded (uvcvideo), so no /dev/video* exists; every card's Capture switch off at 0.
# ON: driver loaded, Capture on at 40/63 + Internal Mic Boost 1 (tested on the Acer's ALC283: peak 6481 from the room).
# Turning ON reads a safety notice (cam + mic on, shared on this LAN only, how to turn off), then the PERV bit; OFF says so too.
# While ON, mu_lan.py serves /cam.jpg /cam.mjpg /mic.wav on :47475 to private addresses with ?t=<kit>/cm_token. mu_perv.sh separately calls out ANY program that opens a camera or mic.
M=$(cd "$(dirname "$0")" && pwd); ST=/run/mu_cm.on
caps() { for n in $(sed -n 's/^ *\([0-9][0-9]*\) \[.*/\1/p' /proc/asound/cards 2>/dev/null); do
	amixer -c "$n" scontrols 2>/dev/null | grep -q "'Capture'" && echo "$n"; done; }
say() { [ -f "$M/perv/perv_$1.wav" ] && command -v aplay >/dev/null || return 0     # loud like mu_roast.sh (Dan 12/04 "louder next time")
	v=$(amixer sget Master 2>/dev/null | sed -n 's/.*\[\([0-9]*\)%\].*/\1/p' | head -1)
	jack=$(amixer contents 2>/dev/null | grep -A2 -E "name='(Headphone|Headset|Front Headphone)[^']*Jack'" | grep -c "values=on")
	if [ "${jack:-0}" -gt 0 ]; then amixer -q sset Master 40% unmute 2>/dev/null     # ears first: headphones get 40%
	else for c in Speaker PCM; do amixer -q sset "$c" 100% unmute 2>/dev/null; done; amixer -q sset Master 99% unmute 2>/dev/null; fi
	aplay -q "$M/perv/perv_$1.wav" 2>/dev/null
	[ -n "$v" ] && amixer -q sset Master "$v%" 2>/dev/null; return 0; }
on() {
	modprobe uvcvideo 2>/dev/null
	for n in $(caps); do amixer -q -c "$n" sset Capture 40 cap 2>/dev/null; amixer -q -c "$n" sset "Internal Mic Boost" 1 2>/dev/null; done
	[ -s "$M/cm_token" ] || { head -c 12 /dev/urandom | od -An -tx1 | tr -d ' \n' > "$M/cm_token"; chmod 600 "$M/cm_token"; }   # LAN share token (not in git)
	touch "$ST"; logger -t mu_cm "cam+mic ON, shared on LAN :47475 (/cam.jpg /cam.mjpg /mic.wav, token)"; : > /run/mu_perv.quiet
	say notice; say both; say still; rm -f /run/mu_perv.quiet; }
off() {
	modprobe -r uvcvideo 2>/dev/null || logger -t mu_cm "camera busy, driver stays loaded"
	for n in $(caps); do amixer -q -c "$n" sset Capture 0 nocap 2>/dev/null; done
	rm -f "$ST"; logger -t mu_cm "cam+mic OFF"; [ "$1" = quiet ] || say off; }
st() { c=off; ls /dev/video* >/dev/null 2>&1 && c=on; m=off
	for n in $(caps); do amixer -c "$n" sget Capture 2>/dev/null | grep -q "\[on\]" && m=on; done; echo "CAM $c  MIC $m"; }
case "$1" in
	on) on ;; off) off ;; boot) off quiet ;; status) st ;; say) say "$2" ;;
	toggle|"") if [ -f "$ST" ]; then off; else on; fi ;;
	*) echo "usage: mu_cm.sh on|off|toggle|status"; exit 2 ;;
esac
