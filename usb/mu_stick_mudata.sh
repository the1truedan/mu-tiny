#!/bin/sh
# mu_stick_mudata.sh: add a writable ext4 partition labelled MUDATA in the FREE space at the end of the boot stick
# (a stick written raw from the Alpine ISO is read-only iso9660 and keeps ~all its space unpartitioned).
# Touches nothing that exists: it only appends a new partition after the last one. Refuses unless all hold:
#   the disk is removable, Alpine booted from it, it has no MUDATA yet, and there is at least 1 GB free at the end.
# Run as root:  sh mu_stick_mudata.sh /dev/sdX --yes
set -eu
DISK=${1:-}; [ "${2:-}" = --yes ] || { echo "usage: $0 /dev/sdX --yes   (the boot stick)"; exit 1; }
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
n=${DISK#/dev/}; [ -b "$DISK" ] && [ -d /sys/block/"$n" ] || { echo "not a whole disk: $DISK"; exit 1; }
[ "$(cat /sys/block/"$n"/removable)" = 1 ] || { echo "refusing: $DISK is not removable"; exit 1; }
grep -q "^/dev/$n[0-9p]* /media/" /proc/mounts || grep -q "^/dev/$n /media/" /proc/mounts || { echo "refusing: Alpine did not boot from $DISK"; exit 1; }
m=$(blkid -L MUDATA 2>/dev/null || true); [ -n "$m" ] && { echo "MUDATA already exists: $m"; exit 0; }	# busybox blkid -L exits 0 even with no match
ip route 2>/dev/null | grep -q '^default' || NONET=--no-network	# offline: stick cache only (12/06)
apk add -q ${NONET:-} sfdisk partx e2fsprogs 2>/dev/null || apk add -q ${NONET:-} util-linux e2fsprogs
end=$(sfdisk -d "$DISK" | awk -F'[=,]' '/start=/{s=$2+0; z=$4+0; if (s+z>e) e=s+z} END{print e+0}')
tot=$(cat /sys/block/"$n"/size)
free_mb=$(( (tot - end) / 2048 ))
echo "$DISK: $(( tot / 2048 )) MB, partitions end at $(( end / 2048 )) MB, free at end: $free_mb MB"
[ "$free_mb" -ge 1024 ] || { echo "refusing: under 1 GB free at the end"; exit 1; }
sfdisk -d "$DISK" > /tmp/mu_stick_parttable_before.txt	# backup of the table (also printed below)
cat /tmp/mu_stick_parttable_before.txt
start=$(( (end + 2047) / 2048 * 2048 ))	# 1 MB aligned
echo "start=$start, type=83" | sfdisk --append --no-reread --force "$DISK"
new=$(sfdisk -d "$DISK" | awk -v s="$start" -F'[ :]+' '$0 ~ "start= *"s"," {print $1; exit}')
[ -n "$new" ] || { echo "new partition not found in the table"; exit 1; }
partx -a "$DISK" 2>/dev/null || partx -u "$DISK" 2>/dev/null || true
sleep 1; [ -b "$new" ] || { echo "kernel does not see $new yet: reboot, then run: mkfs.ext4 -L MUDATA $new"; exit 1; }
mkfs.ext4 -q -L MUDATA "$new"
echo "MUDATA_DONE $new ($(blkid -s UUID -o value "$new")); now run mu_node_setup.sh"
