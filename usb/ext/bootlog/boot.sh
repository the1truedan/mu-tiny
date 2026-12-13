#!/bin/sh
# ext/bootlog/boot.sh (Dan 12/13): keep every boot's kernel log and syslog on the stick. /var/log is RAM on µ nodes,
# so a glitchy boot, hang or power cut used to leave nothing behind (Asus GT 745M scare, 12/13).
#   boot.sh        start: new folder <stick>/mu/bootlogs/<UTC boot time>_<host>/, snapshot now, then every 60 s (only when
#                  the logs changed), plus pstore crash records if the kernel left any.
#   boot.sh stop   last snapshot at shutdown and a clean_shutdown marker. A folder WITHOUT the marker = that boot ended in a
#                  hang, crash, forced power-off or reset. Its log is at most 60 s short.
# Started by /etc/local.d/00-mu-bootlog.start / .stop (or mu-ext.start). Keeps the newest 30 boots. Off: remove this folder.
D=/media/mudata/mu/bootlogs
grep -q " /media/mudata " /proc/mounts || exit 0
mkdir -p "$D"
snap() {	# $1 = folder
	dmesg > "$1/dmesg.tmp" 2>/dev/null && mv "$1/dmesg.tmp" "$1/dmesg"
	[ -f /var/log/messages ] && cp /var/log/messages "$1/messages.tmp" && mv "$1/messages.tmp" "$1/messages"
	sync
}
if [ "$1" = stop ]; then
	S=$(cat /run/mu_bootlog.dir 2>/dev/null); [ -d "$S" ] || exit 0
	[ -f /run/mu_bootlog.pid ] && kill "$(cat /run/mu_bootlog.pid)" 2>/dev/null
	snap "$S"; date -u +%Y-%m-%dT%H:%M:%SZ > "$S/clean_shutdown"; sync; exit 0
fi
# already running (loaded twice: local.d and mu-ext.start)
[ -f /run/mu_bootlog.pid ] && kill -0 "$(cat /run/mu_bootlog.pid)" 2>/dev/null && exit 0
up=$(cut -d. -f1 /proc/uptime); B=$(date -u -d @$(( $(date +%s) - up )) +%Y%m%d-%H%M%S 2>/dev/null || date -u +%Y%m%d-%H%M%S)
# the previous boot, before this one gets a folder
P=$(ls -1d "$D"/*/ 2>/dev/null | sort | tail -1); P=${P%/}
S="$D/${B}_$(hostname | cut -c1-40)"; mkdir -p "$S"; echo "$S" > /run/mu_bootlog.dir
{
	echo "boot_utc=$B kernel=$(uname -r) cmdline=$(cat /proc/cmdline)"
	if [ -n "$P" ]; then
		[ -f "$P/clean_shutdown" ] && echo "previous=$(basename "$P") ended clean $(cat "$P/clean_shutdown")" \
			|| echo "previous=$(basename "$P") ended WITHOUT clean shutdown (hang, crash, reset or power cut)"
	fi
} > "$S/info"
# kernel crash records kept across the reboot (efi/ramoops pstore), if any
if ls /sys/fs/pstore/* >/dev/null 2>&1; then mkdir -p "$S/pstore" && cp /sys/fs/pstore/* "$S/pstore/" 2>/dev/null; echo "pstore=$(ls /sys/fs/pstore | wc -l) files copied" >> "$S/info"; fi
# keep the newest 30 boots (only folders inside bootlogs/)
n=$(ls -1d "$D"/*/ 2>/dev/null | wc -l)
[ "$n" -gt 30 ] && ls -1d "$D"/*/ | sort | head -n $((n - 30)) | while read -r o; do rm -rf "$o"; done
snap "$S"
(
	last=""
	while :; do
		sleep 60
		now="$(dmesg 2>/dev/null | wc -c) $(wc -c < /var/log/messages 2>/dev/null)"
		[ "$now" != "$last" ] && { snap "$S"; last="$now"; }
	done
) > /dev/null 2>&1 &
echo $! > /run/mu_bootlog.pid
exit 0
