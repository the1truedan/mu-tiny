#!/bin/sh
# mu_node_setup.sh: turn a booted Alpine USB into a mu node that boots wholly from the USB (Dan 11/29).
# Run once as root on the booted Alpine:  sh /media/usb/mu/mu_node_setup.sh [user]
# Every boot after that: hardware name (mu-name), DHCP on every wired NIC, sshd (keys only), doas, Docker,
# chrony, and the mu-tiny image loaded from the USB. Swarm join is left for later (ports below).
#
# Put these next to this script on the USB, in <usb>/mu/:
#   authorized_keys   your ssh public key(s)            (needed: password ssh stays off)
#   mu-name           the naming init script            (this folder)
#   mu_smoke.sh       the smoketest                      (this folder)
#   mu_pwned.sh       PWNED screen + report per machine  (this folder, with mu_cl_probe.py)
#   mu-tiny.tar    optional: `docker save mu-tiny -o mu-tiny.tar` from a build box
#
# Diskless Alpine (booted from the ISO written to USB) keeps changes only through lbu, so this ends with `lbu commit`.
# It never partitions or formats a disk. A stick written raw from the ISO is read-only (iso9660): add a writable ext4
# partition labelled MUDATA first (mu_stick_mudata.sh). With MUDATA, saved settings (lbu), the apk cache, Docker data, the kit and
# the reports all live there. Without it the node still works, but forgets everything at reboot.
set -eu
U=${1:-mu}
[ "$(id -u)" = 0 ] || { echo "run as root"; exit 1; }
HERE=$(cd "$(dirname "$0")" && pwd)
MEDIA=$(awk '$2 ~ /^\/media\// {print $2; exit}' /proc/mounts)
[ -n "$MEDIA" ] || { echo "no /media/* mount: is this the USB boot?"; exit 1; }
BOOTMEDIA=$MEDIA
DISKLESS=0; [ "$(awk '$2=="/"{print $3; exit}' /proc/mounts)" = tmpfs ] && DISKLESS=1	# diskless = root in RAM
MUDATA=$(findfs LABEL=MUDATA 2>/dev/null || blkid -L MUDATA 2>/dev/null || true)	# busybox blkid has no -L (12/04 VM: setup missed MUDATA)
if [ -n "$MUDATA" ]; then
	mkdir -p /media/mudata
	grep -q ' /media/mudata ' /etc/fstab ||	# 12/12: images name MUDATA by UUID; never add a second, label-based line
	 echo "LABEL=MUDATA /media/mudata ext4 defaults,noatime 0 2" >> /etc/fstab
	mountpoint -q /media/mudata || mount /media/mudata
	MEDIA=/media/mudata
fi
RW=0; touch "$MEDIA/.mu_rw" 2>/dev/null && rm -f "$MEDIA/.mu_rw" && RW=1
if [ "$RW" = 1 ] && [ "$HERE" != "$MEDIA/mu" ]; then	# keep the kit on the stick, so boot hooks find it
	mkdir -p "$MEDIA/mu" && cp -a "$HERE"/. "$MEDIA/mu"/ && HERE=$MEDIA/mu
fi
echo "boot media $BOOTMEDIA; data media $MEDIA (writable=$RW); kit $HERE; diskless=$DISKLESS; user=$U"
[ "$RW" = 1 ] || echo "WARNING: $MEDIA is read-only: nothing will survive a reboot (add MUDATA: mu_stick_mudata.sh)"

# 1. Repos (Docker is in community) and an apk cache on the USB, so packages come back offline at boot
V=$(cut -d. -f1,2 /etc/alpine-release)
cat > /etc/apk/repositories <<EOF
$BOOTMEDIA/apks
https://dl-cdn.alpinelinux.org/alpine/v$V/main
https://dl-cdn.alpinelinux.org/alpine/v$V/community
EOF
[ "$DISKLESS" = 1 ] && [ "$RW" = 1 ] && { mkdir -p "$MEDIA/cache"; setup-apkcache "$MEDIA/cache"; }
# Offline PC (no default route): packages from the stick's own cache only. Without --no-network apk kept retrying the
# mirrors and first boot never finished (12/06 offline VM, Dan: "test on 3 systems that run without my network").
if ip route 2>/dev/null | grep -q '^default'; then APK=apk; apk update || echo "apk update: a repo did not answer (Asus 12/06: DNS transient error stopped setup here); the stick cache still has every package"; else APK="apk --no-network"; echo "offline: packages from the stick cache only"; fi
$APK add openssh doas chrony e2fsprogs dnsmasq syslinux cifs-utils mesa-egl mesa-gl mesa-gles mesa-dri-gallium libgomp libstdc++	# mesa GL/EGL + libgomp: Flycast (Dreamcast) through the FSR player;	# syslinux: BIOS boot for mu_install_disk.sh; cifs-utils: LAN game share (mu_push.sh --share) (12/06)
# MU-USER partition step (mu_user_part.sh): exFAT tools, online partition resize, online ext4 grow
$APK add exfatprogs util-linux-misc partx sfdisk e2fsprogs-extra	# partx: not in util-linux-misc (12/04 VM: MU-USER stopped after growing MUDATA)
# Claim the whole stick now, before anything else can stop setup (Asus 12/06: setup died early, 13.6 of 16 GB never used)
[ -n "$MUDATA" ] && [ -f "$HERE/mu_user_part.sh" ] && { sh "$HERE/mu_user_part.sh" "$U" || echo "WARNING: early MU-USER step failed; retried at the end"; }
# PWNED test: GPU drivers' firmware, Mesa OpenCL (rusticl) + Vulkan, python+numpy for the probe, PC-speaker beep.
# rusticl pulls LLVM (~300 MB); on a diskless box that sits in RAM. MU_LITE=1 skips it (Vulkan-only bonus).
$APK add pciutils beep kbd font-terminus alsa-utils mesa-egl mesa-gles python3 vulkan-loader vulkan-tools mesa-dri-gallium mesa-vulkan-intel mesa-vulkan-ati mesa-vulkan-nouveau zstd
# CPU Vulkan (lavapipe) for PCs with no Vulkan GPU (12/10): optional, so a stick whose offline cache predates it still
# finishes setup (the Asus 12/10: no network, apk add stopped setup at "1 error" and the menu never came up)
$APK add mesa-vulkan-swrast || echo "mesa-vulkan-swrast not installed (offline and not in the stick cache): no-GPU games need the network once"
# Docker, OpenCL (rusticl + LLVM/Clang), numpy and disk-install GPU firmware are the second pull (mu_pull2.sh, section 5c), not on
# the stick (Dan 12/07 "go tinier": 125 MB base cache instead of 473). A stick boot's firmware is the read-only modloop's.
touch /lib/firmware/.mu_w 2>/dev/null && rm -f /lib/firmware/.mu_w || echo "firmware: /lib/firmware is read-only (modloop); using the firmware it ships"

# 2. Naming + DHCP every boot (also writes /etc/network/interfaces)
# MU_KEEP_NET=1: a disk install with its own name and static address (e.g. the Acer at .6) keeps them; mu-name not enabled
install -m 0755 "$HERE/mu-name" /etc/init.d/mu-name
if [ "${MU_KEEP_NET:-0}" = 1 ]; then echo "MU_KEEP_NET=1: hostname $(hostname) and /etc/network/interfaces kept"
else rc-update add mu-name boot; rc-service mu-name start; fi
rc-update add networking boot
# 2b. network watcher from the kit (Dan 12/10 hotplug fix): USB drivers for late or reset docks, DHCP retry, no route
# through a card without a link. /etc/mu keeps a copy for a boot where the kit is missing; lbu saves both.
mkdir -p /etc/mu /etc/local.d; install -m 0755 "$HERE/mu_netwatch.sh" /etc/mu/mu_netwatch.sh
printf '#!/bin/sh\nfor K in /media/mudata/mu/mu_netwatch.sh /etc/mu/mu_netwatch.sh; do [ -f $K ] && { (exec sh $K) >/dev/null 2>&1 & exit 0; }; done\n' > /etc/local.d/01-mu-netwatch.start
chmod 0755 /etc/local.d/01-mu-netwatch.start

# 3. User, doas, ssh keys only
id "$U" >/dev/null 2>&1 || adduser -D -s /bin/ash "$U"
# adduser -D leaves "!" (locked): Alpine's sshd (no PAM) then refuses even key logins. "*" = no password, not locked (12/05 VM)
sed -i -E "s/^($U):!:/\1:*:/" /etc/shadow
addgroup "$U" wheel; addgroup -S docker 2>/dev/null; addgroup "$U" docker	# group now; Docker itself comes with the second pull
mkdir -p /etc/doas.d; echo "permit persist :wheel" > /etc/doas.d/00-mu.conf; chmod 0600 /etc/doas.d/00-mu.conf
addgroup "$U" audio; addgroup "$U" input; addgroup "$U" video; addgroup "$U" netdev	# same groups on every µ node (Dan 12/03)
[ -f "$HERE/mu_fetch.sh" ] && { install -m 0755 "$HERE/mu_fetch.sh" /usr/local/bin/mu-fetch; echo "[ -x /usr/local/bin/mu-fetch ] && /usr/local/bin/mu-fetch" > /etc/profile.d/mu_fetch.sh; [ -f /etc/motd.alpine ] || cp /etc/motd /etc/motd.alpine 2>/dev/null; : > /etc/motd; }	# µ PETSCII login banner (Dan 12/03)	# 00-: doas uses the LAST match, so a later nopass rule still wins
if [ -f "$HERE/authorized_keys" ]; then
	install -d -m 0700 -o "$U" -g "$U" /home/"$U"/.ssh
	install -m 0600 -o "$U" -g "$U" "$HERE/authorized_keys" /home/"$U"/.ssh/authorized_keys
	sed -i -E 's/^#?PasswordAuthentication .*/PasswordAuthentication no/; s/^#?PermitRootLogin .*/PermitRootLogin no/' /etc/ssh/sshd_config
	grep -q '^PasswordAuthentication no' /etc/ssh/sshd_config || echo "PasswordAuthentication no" >> /etc/ssh/sshd_config
	grep -q '^PermitRootLogin no' /etc/ssh/sshd_config || echo "PermitRootLogin no" >> /etc/ssh/sshd_config
else
	echo "WARNING: no $HERE/authorized_keys: sshd left on its defaults; add a key and rerun"
fi
[ -t 0 ] && { echo "set a password for $U (doas asks for it):"; passwd "$U"; }
rc-update add sshd default; rc-service sshd restart
# 3b. MU-USER: the exFAT folder that travels with you (image sticks only, see mu_user_part.sh)
[ -n "$MUDATA" ] && [ -f "$HERE/mu_user_part.sh" ] && { sh "$HERE/mu_user_part.sh" "$U" || echo "WARNING: MU-USER step failed; the node still works"; }

# 4. Docker: data on MUDATA (bind-mounted) if there is one, else RAM
if [ -n "$MUDATA" ]; then
	mkdir -p /media/mudata/docker /var/lib/docker
	grep -q ' /var/lib/docker ' /etc/fstab || echo "/media/mudata/docker /var/lib/docker none bind 0 0" >> /etc/fstab
	mountpoint -q /var/lib/docker || mount /var/lib/docker
	echo "docker data on $MUDATA"
else
	echo "NOTE: no MUDATA partition: docker images live in RAM and reload from the USB each boot"
fi
rc-update add chronyd default	# docker: mu_pull2.sh adds its service once it is installed
# cgroups first: at first boot docker started before cgroups and setup stopped (12/04 VM)
rc-update add cgroups boot; rc-service cgroups start || true
rc-service chronyd start || true

# 5. mu-tiny image back into Docker at each boot (diskless RAM forgets it)
mkdir -p /etc/local.d
cat > /etc/local.d/mu-mu-tiny.start <<EOF
#!/bin/sh
T=$HERE/mu-tiny.tar
[ -f "\$T" ] || exit 0
command -v docker >/dev/null || exit 0	# not until the second pull
for i in 1 2 3 4 5 6 7 8 9 10; do docker info >/dev/null 2>&1 && break; sleep 3; done
docker image inspect mu-tiny >/dev/null 2>&1 || docker load -i "\$T" >/dev/null
EOF
chmod 0755 /etc/local.d/mu-mu-tiny.start
# force-wake/power max (mu_max.sh) while the stick holds mu/nosleep; created here, delete it to let the node idle
[ "${MU_SLEEP_OK:-0}" = 1 ] || touch "$HERE/nosleep" 2>/dev/null
# <kit>/menu_at_boot present (MU_MENU_BOOT=1 creates it; stick images default on, Dan 12/06): after the boot bar's READY (/run/mu-ready, max 5 min) the DEK (mu_dek.sh, C64 menu core through FSR 3.1; text launcher if no core) opens on tty1 right after the PWNED screen; ESC leaves it for SHIFT+D/M keys
[ "${MU_MENU_BOOT:-0}" = 1 ] && touch "$HERE/menu_at_boot" 2>/dev/null
# first boot: say whether this PC has a Vulkan GPU for the DEK menu and games; without one the menu boots as the text launcher (mu_vkcheck.sh, 12/09)
echo "vulkan: $(sh "$HERE/mu_vkcheck.sh" -v)"
printf '#!/bin/sh\n(sh %s/mu_max.sh; sh %s/mu_pwned.sh --boot; sh %s/mu_roast.sh; sh %s/mu_cube.sh; [ -f %s/menu_at_boot ] && { i=0; [ -f /etc/mu/bootbar.sh ] && until [ -f /run/mu-ready ] || [ $i -ge 600 ]; do sleep .5; i=$((i+1)); done; [ -f %s/dek/os/dekmenu.so ] && sh %s/mu_dek.sh || python3 %s/mu_menu.py; }; python3 %s/mu_keyd.py) >/dev/null 2>&1 &\n' "$HERE" "$HERE" "$HERE" "$HERE" "$HERE" "$HERE" "$HERE" "$HERE" "$HERE" > /etc/local.d/mu-pwned.start
chmod 0755 /etc/local.d/mu-pwned.start
# <kit>/autotest_at_boot present (Dan 12/10 "reboot and do full tests"): once READY, run the full sweep (mu_job.sh gamut) once
# per machine, in the background; reports/<host>.autotest_done marks it done (delete it to run again); log /tmp/mu_autotest.log
printf '#!/bin/sh\n[ -f %s/autotest_at_boot ] || exit 0\nD=%s/reports/$(hostname).autotest_done; [ -f "$D" ] && exit 0\n(i=0; until [ -f /run/mu-ready ] || [ $i -ge 1200 ]; do sleep .5; i=$((i+1)); done; sleep 60; sh %s/mu_job.sh gamut > /tmp/mu_autotest.log 2>&1; date "+%%F %%T" > "$D"; sync) >/dev/null 2>&1 &\n' "$HERE" "$HERE" "$HERE" > /etc/local.d/mu-autotest.start
chmod 0755 /etc/local.d/mu-autotest.start
# 0.3 (Dan 12/11): NVIDIA Maxwell/Pascal/Volta on nvdriver's nvidia_rs, no NVIDIA driver: once READY, mu_nvrs.sh auto fetches
# only the firmware those chips need (or uses a .run on MU-USER) and loads nvidia_rs; no such card = no-op. Log <kit>/reports/nvrs.log
printf '#!/bin/sh\n(i=0; until [ -f /run/mu-ready ] || [ $i -ge 600 ]; do sleep .5; i=$((i+1)); done; sh %s/mu_nvrs.sh auto) >/dev/null 2>&1 &\n' "$HERE" > /etc/local.d/mu-nvrs.start
chmod 0755 /etc/local.d/mu-nvrs.start
# CUDA profile (Dan 12/12): only with mu.cuda=1 (+ modprobe.blacklist=nouveau) on the kernel line: mu_cuda.sh auto pulls NVIDIA's
# driver to MUSTORE / MU-USER / RAM (never bundled), builds it for this kernel, loads it. Log <kit>/reports/cuda.log
printf '#!/bin/sh\n(i=0; until [ -f /run/mu-ready ] || [ $i -ge 600 ]; do sleep .5; i=$((i+1)); done; sh %s/mu_cuda.sh auto) >/dev/null 2>&1 &\n' "$HERE" > /etc/local.d/mu-cuda.start
chmod 0755 /etc/local.d/mu-cuda.start
# C M (Dan 12/04): camera + mic start OFF every boot (mu_cm.sh boot); mu_perv.sh calls out out loud any program that opens one
printf '#!/bin/sh\n(sh %s/mu_cm.sh boot; exec sh %s/mu_perv.sh) >/dev/null 2>&1 &\n' "$HERE" "$HERE" > /etc/local.d/mu-perv.start
chmod 0755 /etc/local.d/mu-perv.start
# one screen writer at a time (Dan 12/04 "no seizure enducing. hard stop ... powercycle and fix next boot"): mu_fbguard.py kills a
# second /dev/fb0 writer, power-cycles if that fails, and boots the text console after two guard reboots in a row
printf '#!/bin/sh\n(exec python3 %s/mu_fbguard.py) >/dev/null 2>&1 &\n' "$HERE" > /etc/local.d/mu-fbguard.start
chmod 0755 /etc/local.d/mu-fbguard.start
rc-update add local default
/etc/local.d/mu-mu-tiny.start || true
# 5c. second pull (mu_pull2.sh): now if a packs file or the network is there, else at every boot until it is
printf '#!/bin/sh\n(MU_U=%s exec sh %s/mu_pull2.sh --wait) >>/var/log/mu_pull2.log 2>&1 &\n' "$U" "$HERE" > /etc/local.d/mu-pull2.start
chmod 0755 /etc/local.d/mu-pull2.start
MU_U="$U" sh "$HERE/mu_pull2.sh" || echo "WARNING: second pull stopped; it retries at the next boot"
# 5b. fleet stats: node-exporter + RAPL watts for Tower Prometheus (Dan 12/03); mu_max.sh reruns it every boot
sh "$HERE/mu_stats.sh" || true

# 6. Save it to the USB
if [ "$DISKLESS" = 1 ] && [ "$RW" = 1 ]; then
	sed -i -E "s|^#? *LBU_MEDIA=.*|LBU_MEDIA=$(basename "$MEDIA")|" /etc/lbu/lbu.conf
	grep -q '^LBU_MEDIA=' /etc/lbu/lbu.conf || echo "LBU_MEDIA=$(basename "$MEDIA")" >> /etc/lbu/lbu.conf
	lbu include /etc/fstab /etc/init.d/mu-name /etc/init.d/mu-bootbar /etc/mu /etc/local.d /etc/doas.d /usr/local/bin/mu-fetch /etc/profile.d/mu_fetch.sh /etc/motd /home/"$U"
	lbu commit -d
	echo "saved with lbu to $(ls "$MEDIA"/*.apkovl.tar.gz "$MEDIA"/ovl/*.apkovl.tar.gz 2>/dev/null | head -1)"
fi
echo "MU_SETUP_DONE $(hostname) $(ip -4 -o addr show scope global | awk '{print $2, $4}' | tr '\n' ' ')"
echo "swarm later: open nothing extra (Alpine has no firewall by default); swarm uses 2377/tcp, 7946/tcp+udp, 4789/udp"
echo "next: sh $HERE/mu_smoke.sh ; sh $HERE/mu_pwned.sh  (PWNED also runs on tty1 at every boot)"
