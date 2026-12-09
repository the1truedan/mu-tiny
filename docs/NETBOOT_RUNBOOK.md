# µ-tiny netboot runbook (12/06)

Same kernel, initramfs and modloop as the stick, served from Tower. No stick: MUDATA is built in RAM, setup runs as on a stick, nothing is saved between boots.

## Build
`MU_IMG_VERSION=0.2.1 sh tools/mu_build_img.sh --user dtm --authkeys ~/.ssh/id_ed25519.pub --doas-nopass`
- writes the stick image and `build/netboot/` (vmlinuz-lts, initramfs-lts, modloop-lts, apks/, mu-net.apkovl.tar.gz, mudata.tar, boot.ipxe, SHA256SUMS)
- the initramfs comes from `tools/mu_initramfs.sh.inner`. It's the ISO's storage drivers plus wired, USB (r8152) and virtio network drivers. The build fails if any module is lost.

## Serve (Tower, root)
1. Copy the set: `tar -C build/netboot -cf - . | ssh tower "tar -C /mnt/ai-data/vmtest/mu_netboot/set_021 -xf -"`
2. Start serving: `cd /mnt/ai-data/vmtest/mu_netboot && sh mu_netboot_serve.sh set_021 180 [MAC ...]` (the set path is made absolute; a bare name used to become an empty Docker volume, 12/09)``
   - `mu-nbhttp` is busybox-extras httpd on :8098. Alpine's busybox has no httpd.
   - `mu-pxe` is a dnsmasq proxy on br0. It answers only the MACs given, the Asus `40:16:7e:82:c5:1c` by default.
   - Both containers stop themselves after the given number of minutes.
3. iPXE comes from `pxe/undionly-mu.kpxe`, built from `tools/pxe/mu.ipxe` (see `tools/pxe/README`). It gives the Asus a fixed .75, uses DHCP for others, then chains `boot.ipxe`.

## Test in a VM first (Tower)
- Tower's qemu has no user-mode network (`network backend 'user' is not compiled`). Use a tap on libvirt's virbr0 (`mutap1`). That NAT reaches 192.168.1.2:8098.
- Pass the kernel line from boot.ipxe straight to `-kernel/-initrd/-append`. The PXE step is only proven on real hardware.
- 12/06 result: `MU_SETUP_DONE`, MUDATA tmpfs 537 MB, smoke 9/11, numpy 36 GFLOPS (2 vCPU).
  - The two smoke fails are the optional mu-tiny Docker image and tinygrad.
  - "NOT PWNED: gpu" is expected (bochs-drm).

## Gotchas seen 12/06
- In `ssh tower '...'`, a `pgrep -f`/`kill` pattern that also appears in that shell's own command line kills the ssh. Use a script file, or the exact PID.
- On the Acer, `findfs LABEL=MUDATA` returned the internal SSD's old partition. `mu_job.sh disk` therefore reads the mounted `/media/mudata` device first.
- A disk install keeps `mu/menu_at_boot` only if the stick had it. Without that file, the C-64 menu doesn't start at boot (Acer 12/06).
