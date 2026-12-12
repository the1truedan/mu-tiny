#!/bin/sh
# mu_build_img.sh: build the µ-tiny boot stick image, mu-tiny-<VERSION>-x86_64.img (+ .img.xz) (Dan 12/03).
#
# What the image is: p1 "MU-TINY" (FAT32) = the Alpine standard ISO's files (the same ones the sticks run), booted by
# syslinux (BIOS) or grub (EFI), as Alpine's setup-bootable lays out a USB stick; p2 "MUDATA" (ext4) holds
#   /mu                        the kit (usb/ from git HEAD, so untracked keys and reports stay out)
#   /cache                     apk cache, prefilled with every package mu_node_setup.sh adds, so first boot works offline
#   /ovl/mu.apkovl.tar.gz      the overlay the boot line names (apkovl=LABEL=MUDATA:...): first a small one that runs
#                              mu_node_setup.sh once; after that a hook copies in each new lbu commit of the node
# Write it to any stick of 4 GB or more (dd / Etcher / Rufus in DD mode). Everything already on that stick is lost.
#
# Runs on the Mac in an amd64 alpine:<ver> container: no root, no loop mounts (mke2fs -d fills the ext4 directly).
#   sh tools/mu_build_img.sh [--size-mb 3600] [--user mu] [--authkeys FILE] [--doas-nopass] [--menu-boot (default) | --no-menu-boot] [--no-fsr] [--no-xz]
# --authkeys and --doas-nopass are for your own test sticks. Do not use them for a public release image.
set -eu
ALPINE=${ALPINE:-3.24.4}; FLAVOR=${FLAVOR:-standard}

ROOT=$(cd "$(dirname "$0")/.." && pwd); VER=$(cat "$ROOT/VERSION")
SIZE=auto; USERN=mu; AUTH=; NOPASS=0; MENU=1; FSR=1; XZ=1; OUTVER=${MU_IMG_VERSION:-$VER}
while [ $# -gt 0 ]; do case $1 in
	--size-mb) SIZE=$2; shift;; --user) USERN=$2; shift;; --authkeys) AUTH=$2; shift;;
	--doas-nopass) NOPASS=1;; --menu-boot) MENU=1;; --no-menu-boot) MENU=0;; --no-fsr) FSR=0;; --no-xz) XZ=0;; --version) OUTVER=$2; shift;;
	*) echo "unknown option $1"; exit 1;; esac; shift; done
B=$ROOT/build; mkdir -p "$B"; W=$B/work; rm -rf "$W"; mkdir -p "$W/kit"
ISO=alpine-$FLAVOR-$ALPINE-x86_64.iso; URL=https://dl-cdn.alpinelinux.org/alpine/v${ALPINE%.*}/releases/x86_64
if [ ! -f "$B/$ISO" ]; then curl -fL --retry 3 -o "$B/$ISO.part" "$URL/$ISO" && mv "$B/$ISO.part" "$B/$ISO"; fi
curl -fsL --retry 3 "$URL/$ISO.sha256" | (cd "$B" && shasum -a 256 -c -) || { echo "ISO sha256 mismatch: delete $B/$ISO"; exit 1; }
git -C "$ROOT" archive HEAD usb | tar -x -C "$W/kit" --strip-components 1
[ -z "$AUTH" ] || cp "$AUTH" "$W/kit/authorized_keys"
# FSR player bundle (Dan 12/06 "ship fsr in v.2"): fsrvk + its libs + SPIR-V, console cores, DOOM (prboom/dosbox,
# Freedoom, shareware WAD). Not in git (binaries): build/fsr, or MU_FSR_DIR. Without it the DEK menu falls back to text.
F=${MU_FSR_DIR:-$B/fsr}
if [ "$FSR" = 1 ]; then [ -x "$F/fsrvk" ] && [ -d "$F/emu" ] && [ -d "$F/doom" ] || { echo "FSR bundle missing at $F (--no-fsr builds without)"; exit 1; }
	cp -a "$F" "$W/kit/fsr"; rm -f "$W/kit/fsr"/fsrvk.*; echo "fsr: $(du -sh "$W/kit/fsr" | cut -f1), fsrvk $(shasum -a 256 "$F/fsrvk" | cut -c1-12)"
	# gta60 core (Dan 12/07): x11_libretro.so shows the Wine/Xvfb screen in fsrvk; Crysis and GTA III (ext/cdr/cdr_smb.sh) need it.
	# Source: usb/ext/gta60/x11core.c. Binary not in git: build/ext/gta60, or MU_GTA60_CORE.
	X=${MU_GTA60_CORE:-$B/ext/gta60/x11_libretro.so}
	[ -f "$X" ] || { echo "gta60 core missing at $X (Crysis/GTA III need it; --no-fsr builds without)"; exit 1; }
	mkdir -p "$W/kit/ext/gta60"; cp "$X" "$W/kit/ext/gta60/x11_libretro.so"; echo "gta60 core $(shasum -a 256 "$X" | cut -c1-12)"; fi
echo "$USERN" > "$W/kit/.user"; touch "$W/kit/.grow_user";	# first boot adds MU-USER (exFAT) in the free space
 [ "$NOPASS" = 0 ] || touch "$W/kit/.doas_nopass"; [ "$MENU" = 0 ] || touch "$W/kit/.menu_boot"
echo "kit: $(du -sh "$W/kit" | cut -f1) from $(git -C "$ROOT" log -1 --format=%h) (dirty usb/ files are NOT included)"
IMG=mu-tiny-$OUTVER-x86_64.img
docker run --rm --platform linux/amd64 -v "$ROOT:/src:ro" -v "$B:/b" -e ISO="$ISO" -e IMG="$IMG" -e SIZE="$SIZE" -e MU_IMG_KOPT="${MU_IMG_KOPT:-}" -e MU_KERNEL="${MU_KERNEL:-repo}" -e MU_NVRS="${MU_NVRS:-1}" \
	"alpine:${ALPINE%.*}" sh /src/tools/mu_build_img.sh.inner
[ "$XZ" = 0 ] || { rm -f "$B/$IMG.xz"; xz -T0 -6 -k "$B/$IMG"; }
PKS=mu-tiny-packs-$OUTVER.tar	# the second pull, offline copy (mu_pull2.sh)
(cd "$B" && shasum -a 256 "$IMG" $( [ "$XZ" = 0 ] || echo "$IMG.xz") "$PKS" > "$IMG.sha256")
ls -la "$B/$IMG"* "$B/$PKS" | awk '{print $5, $NF}'
echo "write it: diskutil list; diskutil unmountDisk /dev/diskN; sudo dd if=$B/$IMG of=/dev/rdiskN bs=4m; sync"
