#!/bin/sh
# ext/labshare/boot.sh (Dan 12/13 "allow each node to share full r/w all volumes for easy push to all"):
# NFS-export every mounted µ volume (MUSTORE, MUDATA/MUDISK, MU-USER) read-write to this node's own lab subnet only.
# Files written over the share land as uid/gid 1000 (dtm), whoever writes them (all_squash), so a push from any node
# or the Mac never leaves root-owned files behind. Loaded at boot by /etc/local.d/mu-ext.start. Off: remove this folder.
#   From another node:  mount -t nfs <node-ip>:/media/mustore /mnt/x
#   From the Mac:       sudo mount -t nfs -o resvport,rw <node-ip>:/media/mustore /Volumes/x
#   boot.sh stop        remove the exports
L=/media/mudata/mu/ext/labshare; mkdir -p $L 2>/dev/null
[ "$(id -u)" = 0 ] || exec doas sh "$0" "$@"
if [ "${1:-}" = stop ]; then exportfs -ua 2>/dev/null; : > /etc/exports; exit 0; fi
# this node's lab subnet (first up interface with a 10.x / 192.168.x address), as a.b.c.0/24
NET=$(ip -4 -o addr show scope global | awk '{print $4}' | grep -E '^(10|192\.168)\.' | head -1 | awk -F'[./]' '{print $1"."$2"."$3".0/24"}')
[ -n "$NET" ] || { echo "labshare: no lab address yet" >> $L/boot.log; exit 0; }
command -v exportfs >/dev/null || timeout 120 apk add -q nfs-utils >> $L/boot.log 2>&1
command -v exportfs >/dev/null || { echo "labshare: nfs-utils not installed" >> $L/boot.log; exit 0; }
: > /etc/exports; i=1
for v in /media/mustore /media/mudata /media/mu-user; do
	grep -q " $v " /proc/mounts || continue
	case $(awk -v m="$v" '$2==m{print $3; exit}' /proc/mounts) in exfat|vfat) continue ;; esac	# the kernel cannot NFS-export FAT
	echo "$v $NET(rw,sync,no_subtree_check,all_squash,anonuid=1000,anongid=1000,fsid=$i,insecure)" >> /etc/exports; i=$((i+1))
done
rc-service rpcbind start >/dev/null 2>&1; rc-service nfs start >/dev/null 2>&1 || rc-service nfs restart >/dev/null 2>&1
exportfs -ra
echo "$(date '+%F %T') labshare: $(exportfs -v 2>/dev/null | awk 'NR%2==1{printf "%s ",$1}') to $NET" >> $L/boot.log
