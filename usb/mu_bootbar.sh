#!/bin/sh
# µ-tiny boot bar (Dan 12/06: "status bar ... like old windows xp startup"): XP-style marching blocks and the step in
# progress on tty1's bottom row, so a long boot never looks frozen. Text only (mu_fbguard watches /dev/fb0 writers),
# silent while a screen owner (PWNED, roast, cube, DEK, menu, demos) draws, and ends on a READY line with the boot time.
# Never holds up boot: started in the background by /etc/init.d/mu-bootbar, gives up after 20 min.
T=/dev/tty1; K=/media/mudata/mu; R=/run/openrc; E=$(printf '\033'); i=0; ok=0
up() { cut -d. -f1 /proc/uptime; }
owner() { pgrep -f 'mu_pwned|mu_roast|mu_cube|mu_dek|mu_menu|mu_intro|mu_demo_gl|mu_play' >/dev/null 2>&1; }
step() {
	if [ -f $K/firstboot.log ] && [ ! -f $K/.setup_done ]; then
		l=$(grep -v '^[[:space:]]*$' $K/firstboot.log 2>/dev/null | tail -1 | tr -cd '[:print:]' | cut -c1-44)
		echo "first boot setup: ${l:-starting}"; return; fi
	s=$(ls $R/starting 2>/dev/null | head -1)
	case $s in "") ;; local) echo "starting mu-tiny"; return ;; networking) echo "starting the network"; return ;;
		*) echo "starting $s"; return ;; esac
	pgrep -f 'docker load' >/dev/null 2>&1 && { echo "loading the mu-tiny image"; return; }
	[ "$(cat $R/softlevel 2>/dev/null)" = default ] && [ -e $R/started/local ] || { echo "starting services"; return; }
}
draw() {
	set -- "$1" $(stty size < $T 2>/dev/null); r=${2:-25}; c=${3:-80}
	p=$((i % 16)); b=""; n=0
	while [ $n -lt 13 ]; do
		if [ $n -ge $((p - 3)) ] && [ $n -lt $p ]; then b="$b${E}[44m  ${E}[0m "; else b="$b   "; fi; n=$((n + 1)); done
	m=$(printf '%s' "$1" | cut -c1-$((c - 52)))
	printf '%s' "${E}7${E}[${r};1H${E}[2K µ-tiny [${b}] $(up)s  $m${E}8" > $T 2>/dev/null
}
while [ "$(up)" -lt 1200 ]; do
	if owner; then ok=0; sleep 1; continue; fi
	s=$(step)
	if [ -z "$s" ]; then ok=$((ok + 1)); [ $ok -ge 8 ] && break; else ok=0; fi
	draw "${s:-almost there}"; i=$((i + 1)); sleep 0.25
done
ip=$(ip -4 -o addr show scope global 2>/dev/null | awk '{print $4}' | cut -d/ -f1 | head -1); t=$(up)
echo "READY ${t}s after power-on, ${ip:-no network}" > /run/mu-ready
set -- $(stty size < $T 2>/dev/null)
printf '%s' "${E}7${E}[${1:-25};1H${E}[2K${E}[30;42m µ-tiny READY in ${t}s · ${ip:-no network} · SHIFT+M menu · SHIFT+D demo ${E}[0m${E}8" > $T 2>/dev/null
