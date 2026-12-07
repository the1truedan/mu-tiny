#!/bin/sh
# mu_pull2.sh [--wait]: the second pull (Dan 12/07 "go tinier"). The stick image carries only the base packages (boot, network, ssh,
# disks, Mesa/Vulkan for the menu and games). This adds the rest after boot: Docker, OpenCL compute (Mesa rusticl, which brings
# Clang and libclc) and numpy, plus GPU firmware where /lib/firmware is writable (disk installs; a stick boot uses the firmware in
# the read-only modloop). Sources, first found wins:
#   1. a packs file, mu-tiny-packs-<ver>.tar, on any mounted disk: copy it to the stick's MU-TINY or MU-USER partition from any
#      Mac or PC (offline PCs). Checked against packs.sha256 in the kit when that file is there.
#   2. the network (Alpine's mirrors), once the node has a default route.
# Packages land in the stick's apk cache and the saved package list (lbu), so later boots reinstall them offline.
# --wait (every boot, from /etc/local.d/mu-pull2.start): retries every 30 s for 2 h. While waiting, /run/mu-pull2-pending exists.
# Ends with PULL2_DONE, PULL2_HAVE (nothing to do) or PULL2_PENDING.
PK2="docker py3-numpy opencl mesa-rusticl"	# one line: the image builder reads it to make the packs file
FW="linux-firmware-i915 linux-firmware-amdgpu linux-firmware-radeon linux-firmware-nvidia"
[ "${MU_LITE:-0}" = 1 ] && PK2="docker py3-numpy"
K=$(cd "$(dirname "$0")" && pwd); U=${MU_U:-$(cat "$K/.user" 2>/dev/null || echo mu)}
mkdir /run/mu-pull2.lock 2>/dev/null || { echo "PULL2_BUSY: another mu_pull2.sh is running"; exit 0; }
trap 'rmdir /run/mu-pull2.lock 2>/dev/null' EXIT
have() { for p in $PK2; do apk info -e "$p" >/dev/null 2>&1 || return 1; done; }
online() { ip route 2>/dev/null | grep -q '^default'; }
packs() {	# mounted disks first; then any unmounted partition (a second USB stick), mounted read-only at /run/mu-pk (12/07 VM:
	# the stick's own MU-TINY partition is full of boot files, so the packs file goes on MU-USER or on any other stick)
	f=$(ls /media/*/mu-tiny-packs-*.tar /media/*/*/mu-tiny-packs-*.tar /run/mu-pk/mu-tiny-packs-*.tar 2>/dev/null | head -1); [ -n "$f" ] && { echo "$f"; return; }
	for p in $(awk 'NR>2 && $4 ~ /^(sd|nvme|mmcblk|vd)/ {print "/dev/"$4}' /proc/partitions); do	# whole disks too: a stick formatted with no partition table is sdb, not sdb1 (12/07 VM)
		grep -q "^$p " /proc/mounts && continue
		mkdir -p /run/mu-pk; mount -o ro "$p" /run/mu-pk 2>/dev/null || continue
		f=$(ls /run/mu-pk/mu-tiny-packs-*.tar 2>/dev/null | head -1); [ -n "$f" ] && { echo "$f"; return; }; umount /run/mu-pk
	done; }
try() {
	P=$(packs); C=$(readlink -f /etc/apk/cache 2>/dev/null)
	if [ -n "$P" ] && [ -d "$C" ]; then
		if [ -f "$K/packs.sha256" ] && [ "$(sha256sum "$P" | cut -d' ' -f1)" != "$(cut -d' ' -f1 "$K/packs.sha256")" ]; then
			echo "packs: $P does not match $K/packs.sha256 (another version?), skipped"
		else echo "packs: $P -> $C"; tar -x -C "$C" -f "$P"; x=$?; umount /run/mu-pk 2>/dev/null
			[ $x = 0 ] && apk add --no-network $PK2 && return 0; echo "packs: install from the file failed"; fi
		umount /run/mu-pk 2>/dev/null
	fi
	online && { apk update -q || echo "apk update: a repo did not answer"; apk add $PK2 && return 0; }
	return 1
}
dock() {	# Docker after it is installed: group, service, mu-tiny image (was in mu_node_setup.sh section 4)
	command -v dockerd >/dev/null || return 0
	addgroup "$U" docker 2>/dev/null
	rc-update add docker default >/dev/null 2>&1; rc-service cgroups start >/dev/null 2>&1
	rc-service docker status >/dev/null 2>&1 || rc-service docker start || echo "WARNING: docker did not start; see /var/log/docker.log"
	[ -x /etc/local.d/mu-mu-tiny.start ] && /etc/local.d/mu-mu-tiny.start
	return 0
}
if have; then rm -f /run/mu-pull2-pending; dock; echo "PULL2_HAVE $PK2"; exit 0; fi
n=0
until try; do
	touch /run/mu-pull2-pending
	if [ "${1:-}" != --wait ] || [ $n -ge 240 ]; then
		echo "PULL2_PENDING: no packs file and no network. Copy mu-tiny-packs-*.tar to the stick, or plug in a cable; it retries each boot"; exit 0; fi
	n=$((n + 1)); sleep 30
done
rm -f /run/mu-pull2-pending
if touch /lib/firmware/.mu_w 2>/dev/null; then rm -f /lib/firmware/.mu_w
	if online; then apk add $FW || echo "firmware: install failed"; else echo "firmware: a disk install gets GPU firmware from the network; none now"; fi; fi
dock
grep -q '^LBU_MEDIA=' /etc/lbu/lbu.conf 2>/dev/null && lbu commit -d && echo "saved (lbu)"
echo "PULL2_DONE $PK2"
