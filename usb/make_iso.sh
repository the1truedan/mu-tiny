#!/bin/sh
# make_iso.sh - v0.3.0 final - Creates a bootable ISO from the Docker image
set -e

VERSION="0.3.0"
IMAGE="mu-tiny:${VERSION}"
ISO="../mu-tiny-${VERSION}.iso"
WORK="/tmp/mu_iso_$$"

say() { echo "µ-iso: $*"; }

say "Building bootable ISO for mu-tiny v${VERSION} using Docker image ${IMAGE}..."

docker image inspect "$IMAGE" >/dev/null 2>&1 || {
    say "ERROR: Docker image $IMAGE not found. Load it first with: docker load -i release/mu-tiny-0.3.0.tar.gz"
    exit 1
}

mkdir -p "$WORK/LiveOS" "$WORK/boot"

# Extract rootfs from the Docker image
say "Extracting rootfs from Docker image..."
docker run --rm -v "$WORK:/out" "$IMAGE" sh -c 'tar --exclude=/proc --exclude=/sys --exclude=/dev -czf /out/rootfs.tar.gz /' 

mv "$WORK/rootfs.tar.gz" "$WORK/LiveOS/rootfs.img.gz"

# Add basic bootloader (can be expanded)
cat > "$WORK/boot/grub.cfg" << INNER
set timeout=5
menuentry "mu-tiny v0.3.0 Sunbeam" {
    linux /boot/vmlinuz quiet
    initrd /boot/initrd.img
}
INNER

say "Creating hybrid bootable ISO..."
xorriso -as mkisofs -r -V "MU-TINY-${VERSION}" \
    -isohybrid-mbr /usr/share/syslinux/isohdpfx.bin \
    -eltorito-boot boot/isolinux.bin -boot-load-size 4 -boot-info-table \
    -o "$ISO" "$WORK"

say "SUCCESS: Created $ISO ($(du -h "$ISO" | cut -f1))"
ls -lh "$ISO"
rm -rf "$WORK"
