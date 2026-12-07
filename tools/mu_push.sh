#!/bin/sh
# mu_push.sh: push this repo's committed kit to µ-tiny nodes on the LAN (Dan 12/06: "once installed, can it receive pushes
# so i can orchestrate patches on my LAN"). Works the same for a stick, a disk install (mu_install_disk.sh) or a big USB3
# data stick: every node keeps its kit in /media/mudata/mu.
#   sh tools/mu_push.sh [--dry] [--find] [--fsr] [--restart-menu] [user@host ...]
# Nodes: the arguments, else ~/.config/mu-tiny/dek_nodes (one user@host per line), plus with --find every node that answers
# mu_lan.py's beacon (UDP 47474) within 6 s (user: MU_USER, default dtm). Each node, over ssh (key login + doas, which the
# stick sets up): git HEAD's usb/ into /media/mudata/mu (the node's own reports/ and tune files stay), /etc/mu/bootbar.sh
# refreshed, settings saved (lbu commit) on RAM-system nodes, mu/.pushed = the commit. --fsr also sends build/fsr (swapped in
# whole, so a running player keeps its old copy until it restarts). --restart-menu restarts the DEK so new entries show.
# --share: the node mounts the LAN game share (//192.168.1.2/ai-data, read-only, at /mnt/ai-data) for the share games
# (Crysis, GTA III, DOS DOOM, C64): the login comes from ~/.config/mu-tiny/cifs-ai-data.cred on THIS machine, never from
# the repo or the image; also pulls alpine:latest for the Wine box if the node lacks it.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd); DRY=0; FIND=0; FSR=0; RM=0; SH=0; N=""
for a in "$@"; do case $a in --dry) DRY=1 ;; --find) FIND=1 ;; --fsr) FSR=1 ;; --restart-menu) RM=1 ;; --share) SH=1 ;; -*) echo "unknown $a"; exit 1 ;; *) N="$N $a" ;; esac; done
[ -n "$N" ] || N=$(grep -v '^ *#' "$HOME/.config/mu-tiny/dek_nodes" 2>/dev/null | tr '\n' ' ' || true)
if [ $FIND = 1 ]; then
	F=$(python3 -I -c '
import socket,time,re
s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
try: s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEPORT,1)
except Exception: pass
s.bind(("",47474)); s.settimeout(0.5); t=time.time(); seen={}
while time.time()-t<6:
    try: d,(ip,_)=s.recvfrom(256)
    except socket.timeout: continue
    m=re.match(rb"MUTINY1 ([A-Za-z0-9.-]{1,24})",d)
    if m: seen[ip]=m.group(1).decode()
for ip,h in seen.items(): print(ip,h)')
	echo "$F" | sed '/^$/d; s/^/found: /'
	for ip in $(echo "$F" | cut -d' ' -f1); do case " $N " in *"@$ip "*) ;; *) N="$N ${MU_USER:-dtm}@$ip" ;; esac; done
fi
[ -n "$(echo $N)" ] || { echo "no nodes: give user@host, fill ~/.config/mu-tiny/dek_nodes, or use --find"; exit 1; }
C=$(git -C "$ROOT" log -1 --format=%h); [ -z "$(git -C "$ROOT" status --porcelain -- usb)" ] || echo "note: uncommitted usb/ changes are NOT pushed (HEAD $C only)"
SSHO="-o BatchMode=yes -o ConnectTimeout=6 -o StrictHostKeyChecking=accept-new"
for n in $N; do
	if [ $DRY = 1 ]; then echo "$n: would push $C$([ $FSR = 1 ] && echo ' + fsr')"; continue; fi
	# shellcheck disable=SC2086
	if ! git -C "$ROOT" archive HEAD usb ':!usb/reports' | ssh $SSHO "$n" "set -e; K=/media/mudata/mu; [ -d \$K ] || { echo NO_KIT; exit 3; }
		T=\$(mktemp -d /tmp/mupush.XXXXXX); tar -x -C \$T; doas -n cp -a \$T/usb/. \$K/; rm -rf \$T
		[ -d /etc/mu ] && doas -n install -m 0755 \$K/mu_bootbar.sh /etc/mu/bootbar.sh
		echo '$C' | doas -n tee \$K/.pushed >/dev/null
		[ \"\$(awk '\$2==\"/\"{print \$3; exit}' /proc/mounts)\" = tmpfs ] && doas -n lbu commit -d
		echo \"kit $C on \$(hostname)\""; then echo "$n: FAILED (kit)"; continue; fi
	if [ $FSR = 1 ]; then
		[ -x "$ROOT/build/fsr/fsrvk" ] || { echo "$n: no build/fsr to send"; continue; }
		tar -C "$ROOT/build" -cf - fsr | ssh $SSHO "$n" "set -e; K=/media/mudata/mu; doas -n rm -rf \$K/.fsr_new; doas -n mkdir -p \$K/.fsr_new
			doas -n tar -x -C \$K/.fsr_new; doas -n rm -rf \$K/fsr.old; [ -d \$K/fsr ] && doas -n mv \$K/fsr \$K/fsr.old; doas -n mv \$K/.fsr_new/fsr \$K/fsr
			doas -n rm -rf \$K/.fsr_new; echo \"fsr \$(sha256sum \$K/fsr/fsrvk | cut -c1-12) on \$(hostname)\"" || echo "$n: FAILED (fsr)"
		G=$ROOT/build/ext/gta60/x11_libretro.so	# gta60 core for Crysis/GTA III (12/07), same as the image builder adds
		[ -f "$G" ] && { cat "$G" | ssh $SSHO "$n" "set -e; D=/media/mudata/mu/ext/gta60; doas -n mkdir -p \$D; doas -n tee \$D/.x11.new >/dev/null
			doas -n mv -f \$D/.x11.new \$D/x11_libretro.so; echo \"gta60 core \$(sha256sum \$D/x11_libretro.so | cut -c1-12) on \$(hostname)\"" || echo "$n: FAILED (gta60 core)"; }
	fi
	if [ $SH = 1 ]; then
		CR=$HOME/.config/mu-tiny/cifs-ai-data.cred; [ -f "$CR" ] || { echo "$n: no $CR"; continue; }
		ssh $SSHO "$n" "set -e; doas -n sh -c 'umask 077; cat > /etc/cifs-ai-data.cred'; doas -n mkdir -p /mnt/ai-data; command -v mount.cifs >/dev/null || doas -n apk add -q cifs-utils
			grep -q ' /mnt/ai-data cifs' /etc/fstab || echo '//192.168.1.2/ai-data /mnt/ai-data cifs ro,vers=3.1.1,credentials=/etc/cifs-ai-data.cred,uid=1000,gid=1000,cache=strict,rsize=4194304,_netdev,nofail 0 0' | doas -n tee -a /etc/fstab >/dev/null
			grep -q ' /mnt/ai-data ' /proc/mounts || doas -n mount /mnt/ai-data
			docker image inspect alpine:latest >/dev/null 2>&1 || doas -n docker pull -q alpine:latest >/dev/null
			[ \"\$(awk '\$2==\"/\"{print \$3; exit}' /proc/mounts)\" = tmpfs ] && doas -n lbu commit -d
			echo \"share \$(ls /mnt/ai-data/games/cdr | wc -l) cdr files on \$(hostname)\"" < "$CR" || echo "$n: FAILED (share)"
	fi
	[ $RM = 1 ] && ssh $SSHO "$n" "doas -n sh -c 'kill \$(cat /tmp/mu_dek.pid) 2>/dev/null; pkill -x fsrvk; sleep 1; cd /media/mudata/mu && DEK_BOOT=0 nohup sh mu_dek.sh > /tmp/mu_dek.out 2>&1 < /dev/null &'; echo menu restarted" || true
done
