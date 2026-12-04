#!/bin/sh
# mu_user_part.sh: first boot of a µ-tiny image stick. Use the stick's free space for two things (Dan 12/04):
#   1. grow MUDATA (ext4, Linux only: settings, apk cache, Docker) by half the free space, at most 16 GiB more;
#   2. add MU-USER (exFAT) in the rest: the folder you take with you. Windows, macOS and Linux all read and write it
#      with no extra software. Plug in, boot, compute, shut down: your files and agent sessions come with you.
# Runs only when the kit holds .grow_user (mu_build_img.sh sets it), MUDATA is partition 2 of an MBR disk and there is
# no partition 3. Everything happens on the running stick, with no reboot: the kernel learns the new sizes through
# resizepart/partx, and ext4 grows while mounted. Hand-made sticks (no .grow_user) are never touched.
# Usage (root): sh mu_user_part.sh <user>
set -eu
U=${1:-mu}; HERE=$(cd "$(dirname "$0")" && pwd)
[ -f "$HERE/.grow_user" ] || { echo "mu-user: no .grow_user flag, partitions left as they are"; exit 0; }
P2=$(findfs LABEL=MUDATA 2>/dev/null || true)
case "$P2" in /dev/sd?2|/dev/vd?2) DISK=${P2%2}; N=$(basename "$DISK") ;; /dev/nvme*p2|/dev/mmcblk*p2) DISK=${P2%p2}; N=$(basename "$DISK") ;;
	*) echo "mu-user: MUDATA is '$P2', not partition 2; left alone"; exit 0 ;; esac
[ -e "${P2%2}3" ] || [ -e "${DISK}p3" ] && { echo "mu-user: partition 3 exists; left alone"; exit 0; }
sfdisk -d "$DISK" | grep -q '^label: dos' || { echo "mu-user: not an MBR stick; left alone"; exit 0; }
TOT=$(cat /sys/block/$N/size); P2S=$(cat /sys/block/$N/$(basename "$P2")/start); P2N=$(cat /sys/block/$N/$(basename "$P2")/size)
END=$(( P2S + P2N )); FREE=$(( TOT - END - 2048 ))
[ "$FREE" -gt $(( 256 * 2048 )) ] || { echo "mu-user: only $(( FREE / 2048 )) MB free; no MU-USER"; rm -f "$HERE/.grow_user"; exit 0; }
GROW=$(( FREE / 2 )); [ "$GROW" -le $(( 16 * 1024 * 2048 )) ] || GROW=$(( 16 * 1024 * 2048 ))
GROW=$(( GROW / 2048 * 2048 ))	# whole MiB
NEW2=$(( P2N + GROW )); S3=$(( (P2S + NEW2 + 2047) / 2048 * 2048 )); N3=$(( TOT - S3 ))
echo "mu-user: MUDATA $(( P2N / 2048 )) -> $(( NEW2 / 2048 )) MB, MU-USER $(( N3 / 2048 )) MB"
# 1. grow p2 (table, then kernel, then the mounted ext4)
echo "$P2S,$NEW2" | sfdisk -q -N 2 --no-reread --no-tell-kernel "$DISK"
resizepart "$DISK" 2 "$NEW2"
resize2fs "$P2" >/dev/null
# 2. p3 exFAT (MBR type 7), kernel told with partx, then formatted
echo "$S3,$N3,7" | sfdisk -q -a --no-reread --no-tell-kernel "$DISK"
partx -a --nr 3 "$DISK"
P3=$( [ -e "${DISK}3" ] && echo "${DISK}3" || echo "${DISK}p3" )
for i in 1 2 3 4 5; do [ -b "$P3" ] && break; mdev -s 2>/dev/null; sleep 1; done
mkfs.exfat -q -L MU-USER "$P3" >/dev/null 2>&1 || mkfs.exfat -L MU-USER "$P3"
# 3. mount it every boot as the user's own; nofail, so a missing or Windows-locked MU-USER never stops the boot
UID_=$(id -u "$U" 2>/dev/null || echo 1000); GID_=$(id -g "$U" 2>/dev/null || echo 1000)
mkdir -p /media/mu-user
grep -q '^LABEL=MU-USER ' /etc/fstab || echo "LABEL=MU-USER /media/mu-user exfat defaults,noatime,nofail,uid=$UID_,gid=$GID_,fmask=0133,dmask=0022 0 0" >> /etc/fstab
mount /media/mu-user
mkdir -p /media/mu-user/Documents /media/mu-user/sessions /media/mu-user/reports
cat > /media/mu-user/README.txt <<'E'
MU-USER: your µ-tiny folder.
Windows, macOS and Linux can all open this partition. Put your files in Documents.
When µ-tiny runs, it keeps your agent sessions (sessions) and the machine reports (reports) here,
so they come with you to the next computer.
The other parts of this stick (MU-TINY and MUDATA) are µ-tiny's own. Do not format them.
E
# 4. the user's agent session folders live on MU-USER (links from home; home itself is saved by lbu)
H=/home/$U
if [ -d "$H" ]; then
	for d in .claude .agentsview; do
		[ -e "$H/$d" ] && [ ! -L "$H/$d" ] && { cp -a "$H/$d"/. "/media/mu-user/sessions/${d#.}"/ 2>/dev/null || true; rm -rf "$H/$d"; }
		mkdir -p "/media/mu-user/sessions/${d#.}"; ln -sfn "/media/mu-user/sessions/${d#.}" "$H/$d"
	done
	ln -sfn /media/mu-user "$H/MU-USER"; chown -h "$U:$U" "$H/MU-USER" "$H/.claude" "$H/.agentsview"
fi
rm -f "$HERE/.grow_user"; sync
echo "MU_USER_DONE $P3 $(( N3 / 2048 )) MB"
