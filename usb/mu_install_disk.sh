#!/bin/sh
# mu_install_disk.sh: put this µ-tiny stick onto the PC's own disk (Dan 12/06: "install to local ssd for remote
# orchestration"). The disk gets the stick's layout and boots the same way (RAM system + saved settings):
#   p1 MU-DISK (FAT32: kernel, apks, EFI boot)   p2 MUDISK (ext4: settings overlay, apk cache, Docker data, the kit)
# p2 fills the rest of the disk. The labels differ from the stick's (MU-TINY / MUDATA), so a stick plugged in later never
# mounts the disk's data or the other way round (Acer 12/06: its disk install and the stick both said MUDATA).
# MU_DISK_GB=N (Dan 12/13): p2 MUDISK gets N GB and p3 becomes MUSTORE (btrfs, models/isos/scratch/steam/seaweed),
# the same store layout the stick nodes mount at /media/mustore. Unset: p2 fills the disk, as before.
# ERASES the target disk. Asks for the disk and the word ERASE; scripted use: mu_install_disk.sh --yes-erase /dev/sdX
set -eu
[ "$(id -u)" = 0 ] || exec doas sh "$0" "$@"
say() { echo "µ-install: $*"; }
pp() { case $1 in *[0-9]) echo "${1}p$2" ;; *) echo "$1$2" ;; esac; }	# nvme0n1 -> nvme0n1p1, sda -> sda1
SRC2=$(awk '$2=="/media/mudata"{print $1; exit}' /proc/mounts)
[ -b "${SRC2:-/x}" ] || { say "MUDATA is not mounted: boot this PC from the µ-tiny stick first"; exit 1; }
SRCD=/dev/$(basename "$(readlink -f /sys/class/block/${SRC2#/dev/}/..)"); SRC1=$(pp $SRCD 1)
blkid $SRC1 | grep -q 'LABEL="MU-TINY"' || { say "$SRC1 is not the stick's MU-TINY partition"; exit 1; }
list() { for b in /sys/block/*; do n=${b##*/}
	case $n in loop*|ram*|zram*|sr*|md*|dm-*|mmcblk*boot*) continue ;; esac
	[ /dev/$n = $SRCD ] && continue; s=$(cat $b/size); [ "$s" -gt 4194304 ] || continue	# 2 GB at least
	echo "/dev/$n $(( s / 2097152 )) $(cat $b/removable) $(cat $b/device/model 2>/dev/null | tr -s ' ' | sed 's/ *$//')"; done; }
if [ "${1:-}" = --yes-erase ] && [ -n "${2:-}" ]; then T=$2
else
	clear 2>/dev/null || true
	echo "µ-tiny: INSTALL TO THIS PC'S DISK"; echo
	echo "This copies the µ-tiny stick ($SRCD) onto a disk inside this PC and ERASES that disk."
	echo "Afterwards the PC boots µ-tiny without the stick, with ssh on the network for remote orchestration."; echo
	echo "Disks (the stick is not listed):"
	list | while read -r d g r m; do printf '  %-14s %6s GB  %s%s\n' "$d" "$g" "$([ "$r" = 1 ] && echo 'USB ')" "$m"; done
	[ -n "$(list)" ] || { say "no other disk found"; sleep 5; exit 1; }
	echo; printf 'Type the disk to erase (e.g. %s), or just Enter to quit: ' "$(list | head -1 | cut -d' ' -f1)"; read -r T
	[ -n "$T" ] || { say "nothing changed"; exit 0; }
	printf 'EVERYTHING on %s will be erased. Type ERASE to go on: ' "$T"; read -r c
	[ "$c" = ERASE ] || { say "stopped, nothing changed"; sleep 2; exit 0; }
fi
list | grep -q "^$T " || { say "$T is not one of the listed disks"; exit 1; }
grep -q "^$T" /proc/mounts && { say "$T has mounted partitions (another system?): unmount them first"; exit 1; }
N1=$(( $(blockdev --getsize64 $SRC1) / 512 ))
say "1/5 new layout on $T (MU-DISK $(( N1 / 2048 )) MB + MUDISK the rest)"
dd if=/dev/zero of=$T bs=1M count=8 conv=fsync 2>/dev/null
if [ -n "${MU_DISK_GB:-}" ]; then N2=$(( MU_DISK_GB * 2097152 ))
	printf 'label: dos\nstart=2048, size=%s, type=c, bootable\nstart=%s, size=%s, type=83\nstart=%s, type=83\n' $N1 $(( 2048 + N1 )) $N2 $(( 2048 + N1 + N2 )) | sfdisk -q $T
else printf 'label: dos\nstart=2048, size=%s, type=c, bootable\nstart=%s, type=83\n' $N1 $(( 2048 + N1 )) | sfdisk -q $T; fi
partx -u $T 2>/dev/null || blockdev --rereadpt $T 2>/dev/null || true; mdev -s 2>/dev/null || true; sleep 2
T1=$(pp $T 1); T2=$(pp $T 2); [ -b $T1 ] && [ -b $T2 ] || { say "the kernel does not see $T1/$T2: reboot and run this again"; exit 1; }
mkfs.vfat -F 32 -n MU-DISK $T1 >/dev/null 2>&1 || mkfs.vfat -n MU-DISK $T1 >/dev/null
mkfs.ext4 -q -F -L MUDISK $T2
if [ -n "${MU_DISK_GB:-}" ]; then T3=$(pp $T 3); [ -b $T3 ] || { say "the kernel does not see $T3: reboot and run this again"; exit 1; }
	mkfs.btrfs -q -f -L MUSTORE $T3; mkdir -p /tmp/mu_inst/st; mount $T3 /tmp/mu_inst/st
	for s in models isos scratch steam seaweed; do btrfs -q subvolume create /tmp/mu_inst/st/$s; chown 1000:1000 /tmp/mu_inst/st/$s; done
	umount /tmp/mu_inst/st; say "   MUSTORE on $T3 ($(( $(blockdev --getsize64 $T3) / 1000000000 )) GB)"; fi
M=/tmp/mu_inst; mkdir -p $M/s1 $M/t1 $M/t2
say "2/5 boot files"
mount -o ro $SRC1 $M/s1; mount $T1 $M/t1
cp -r $M/s1/. $M/t1/
for f in $M/t1/boot/syslinux/syslinux.cfg $M/t1/boot/grub/grub.cfg; do [ -f $f ] || continue
	sed -i -E -e 's#apkovl=(LABEL=MUDATA|UUID=[0-9a-f-]+):#apkovl=LABEL=MUDISK:#' -e 's|modules=loop,squashfs,sd-mod,usb-storage|modules=loop,squashfs,sd-mod,usb-storage,ahci,nvme|' $f; done
grep -q 'apkovl=LABEL=MUDISK' $M/t1/boot/grub/grub.cfg || { say "boot line patch failed"; exit 1; }
rm -f $M/t1/mu-boot.log*; sync; umount $M/s1 $M/t1
# BIOS boot too (older PCs): syslinux on p1 + its MBR code; EFI boots from p1's EFI/boot either way
if command -v syslinux >/dev/null && [ -f /usr/share/syslinux/mbr.bin ]; then
	syslinux --install --directory /boot/syslinux $T1 && dd if=/usr/share/syslinux/mbr.bin of=$T bs=440 count=1 conv=notrunc 2>/dev/null && say "   BIOS + EFI boot"
else say "   EFI boot only (syslinux not installed)"; fi
say "3/5 settings, packages, Docker data and the kit (Docker pauses)"
dk=0; rc-service docker status >/dev/null 2>&1 && { dk=1; rc-service docker stop >/dev/null 2>&1 || true; }
mount $T2 $M/t2
for x in /media/mudata/* /media/mudata/.[!.]*; do [ -e "$x" ] || continue; case ${x##*/} in lost+found) continue ;; esac; cp -a "$x" $M/t2/; done
[ $dk = 1 ] && rc-service docker start >/dev/null 2>&1 || true
say "4/5 settings point at MUDISK"
o=$M/t2/ovl/mu.apkovl.tar.gz; [ -f $o ] || { say "no saved settings at ovl/mu.apkovl.tar.gz"; exit 1; }
rm -rf $M/ovl; mkdir -p $M/ovl; tar -C $M/ovl -xzf $o
sed -i -E 's#^(LABEL=MUDATA|UUID=[0-9a-f-]+) /media/mudata #LABEL=MUDISK /media/mudata #' $M/ovl/etc/fstab; grep -q '^LABEL=MUDISK ' $M/ovl/etc/fstab || echo "LABEL=MUDISK /media/mudata ext4 defaults,noatime 0 2" >> $M/ovl/etc/fstab
(cd $M/ovl && tar --numeric-owner -czf $o.new $(ls -A)) && mv -f $o.new $o
date '+installed %F %T from the stick' > $M/t2/mu/.on_disk
sync; umount $M/t2; rm -rf $M/ovl
say "5/5 check"; blkid $T1 $T2
say "DONE. Take the stick out and reboot: the PC boots µ-tiny from $T (pick it in the boot menu if it does not)."
