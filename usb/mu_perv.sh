#!/bin/sh
# mu_perv.sh: early warning when ANY program opens a camera or a mic on this node (Dan 12/04, "better early warning with my
# sense of humor"). Root loop, checks once a second which processes hold /dev/video* or a capture pcm (/dev/snd/pcmC*D*c).
# On the moment one opens: SID wolf whistle, "PERRRR VERT! Mic and cam on... NOW. Or was it always on?" + laugh; then if a mic
# is STILL open after all that: "Oh. The mic is still on." Re-arms after both are closed for 3 s. Every open is logged
# (logger -t mu_perv, with the pid and program). Turn the voice off: touch no_perv in this folder (the log still runs).
M=$(cd "$(dirname "$0")" && pwd)
held() { for d in $1; do [ -e "$d" ] && fuser "$d" 2>/dev/null; done | tr -s ' \n' '  '; }
who() { for p in $1; do printf '%s(%s) ' "$p" "$(tr '\0' ' ' < /proc/$p/cmdline 2>/dev/null | cut -c1-60)"; done; }
armed=1; quiet=0
while :; do
	c=$(held "$(ls /dev/video* 2>/dev/null)"); m=$(held "$(ls /dev/snd/pcmC*D*c 2>/dev/null)")
	c=${c# }; m=${m# }
	if [ -n "$c$m" ]; then
		quiet=0
		if [ "$armed" = 1 ] && [ ! -f /run/mu_perv.quiet ]; then
			armed=0; w=both; [ -z "$m" ] && w=cam; [ -z "$c" ] && w=mic
			logger -t mu_perv "$w opened: cam[$(who "$c")] mic[$(who "$m")]"
			if [ ! -f "$M/no_perv" ] && [ -f "$M/perv/perv_$w.wav" ]; then
				sh "$M/mu_cm.sh" say "$w"
				[ -n "$(held "$(ls /dev/snd/pcmC*D*c 2>/dev/null)" | tr -d ' ')" ] && sh "$M/mu_cm.sh" say still
			fi
		fi
	elif [ "$armed" = 0 ]; then
		quiet=$((quiet + 1)); [ "$quiet" -ge 3 ] && { armed=1; logger -t mu_perv "cam+mic closed"; }
	fi
	sleep 1
done
