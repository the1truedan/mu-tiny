#!/bin/sh
# mu_screen.sh: the menu and every game own the whole screen, with no text console under or over them (Dan 12/06:
# "Login timeout and welcome to message sit behind thps"; "no overlays or underlays").
#   sh mu_screen.sh game   (default) before the player starts: no login prompt on the game screen, text console detached
#   sh mu_screen.sh text   before a text screen (mu_menu.py after a held ESC): text console attached again
# Why both: console=tty0 on the kernel line makes Alpine's init add "tty0::respawn:getty" to /etc/inittab, and tty1 has
# its stock getty; both print "Welcome to Alpine" / "Login timed out" onto the screen the player draws on. The init
# script only adds a console getty when no "tty0:" line exists, so the line stays as a harmless "once:/bin/true".
# Logins on Alt+F2..F6 (tty2-6) and over SSH are untouched. Needs root (the menu and players run as root).
# text: on 6.18 writing 1 to the frame buffer vtcon is ignored once it was unbound (E6410 12/09); unbinding the dummy console hands tty1 back
con() { for v in /sys/class/vtconsole/vtcon*; do if grep -q "frame buffer" "$v/name" 2>/dev/null; then echo "$1" > "$v/bind" 2>/dev/null
	elif [ "$1" = 1 ] && grep -q "dummy" "$v/name" 2>/dev/null; then echo 0 > "$v/bind" 2>/dev/null; fi; done; }
case ${1:-game} in
text) con 1 ;;
*)
	if grep -qE '^tty[01]::respawn:' /etc/inittab 2>/dev/null; then
		sed -i -E 's|^(tty[01])::respawn:.*|\1::once:/bin/true|' /etc/inittab && kill -HUP 1 2>/dev/null
		for p in $(ps -o pid,args | awk '/[g]etty/ && ($NF == "tty0" || $NF == "tty1" || $(NF-1) == "tty0" || $(NF-1) == "tty1") {print $1}'); do kill "$p" 2>/dev/null; done
	fi
	printf '\033[2J\033[H\033[?25l' > /dev/tty1 2>/dev/null
	con 0 ;;
esac
exit 0
