#!/bin/sh
# mu_nvrs.sh: NVIDIA Maxwell/Pascal/Volta cards on nvdriver's clean-room nvidia_rs.ko, no NVIDIA driver installed (0.3, Dan 12/11).
# Usage: mu_nvrs.sh [auto|status|fw|load|unload]
#   auto    (boot) do nothing unless this PC has a pre-GSP NVIDIA card; then fw + load. Log: <kit>/reports/nvrs.log
#   status  cards, who drives them, firmware, device nodes
#   fw      get the firmware NVIDIA still requires for these chips (nvrs/mu_nvrs_fw.py): pulls only nv-kernel.o_binary
#           from NVIDIA's 580.178.04 package (~96 MB of 397 MB, byte ranges), extracts 4 small packs, deletes the rest.
#           Offline: drop NVIDIA-Linux-x86_64-580.178.04.run on MU-USER (or any /media/* root) and it is used instead.
#   load    point the kernel at that firmware, take the cards from nouveau, load nvidia_rs for exactly those cards,
#           and make /dev/nvidiactl /dev/nvidiaN /dev/nvidia-uvm, so tinygrad NV and `docker --device` work as with NVIDIA's module
#   unload  undo load: remove the nodes, unload nvidia_rs, give the cards back to nouveau
# Picks: NVIDIA (0x10de) display devices with PCI id 0x1340-0x1dff (GM108 .. GV100). Kepler stays on nouveau (nvdriver
# does not cover it); Turing and newer need GSP firmware, not handled here. A card the firmware console runs on
# (boot_vga=1) is skipped unless MU_NVRS_BOOTVGA=1, so taking it does not blank the only screen.
# Env: MU_NVRS_TARGET=<bdf,...> overrides the pick; MU_NVRS_FW=<dir> firmware root (default <kit>/nvrs/firmware).
#      MU_NVRS_URL="<base> ..." mirrors tried before NVIDIA (default: the lab's Tower copy http://192.168.1.2:8099/nvidia;
#      unreachable = skipped after 8 s; MU_NVRS_URL= turns mirrors off). Dan 12/12.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
FW=${MU_NVRS_FW:-$HERE/nvrs/firmware}
VER=580.178.04
export MU_NVRS_URL="${MU_NVRS_URL-http://192.168.1.2:8099/nvidia}"
say() { echo "nvrs: $*"; }

targets() {	# pre-GSP NVIDIA display devices, as a space list of BDFs
	[ -n "${MU_NVRS_TARGET:-}" ] && { echo "$MU_NVRS_TARGET" | tr ',' ' '; return; }
	for d in /sys/bus/pci/devices/*; do
		[ "$(cat "$d/vendor")" = 0x10de ] || continue
		case $(cat "$d/class") in 0x03*) ;; *) continue ;; esac
		id=$(( $(cat "$d/device") ))
		[ "$id" -ge $((0x1340)) ] && [ "$id" -lt $((0x1e00)) ] || continue
		[ "$(cat "$d/boot_vga" 2>/dev/null || echo 0)" = 1 ] && [ "${MU_NVRS_BOOTVGA:-0}" != 1 ] && { say "$(basename "$d") runs the boot screen; skipped (MU_NVRS_BOOTVGA=1 to take it)" >&2; continue; }
		basename "$d"
	done | tr '\n' ' '
}

drv() { basename "$(readlink "/sys/bus/pci/devices/$1/driver" 2>/dev/null)" 2>/dev/null || echo none; }

fw_ok() { for f in gp10x gp100 gm20x gv100; do [ -s "$FW/nvidia-rs/$VER/$f.fw" ] || return 1; done; }

do_fw() {
	fw_ok && { say "firmware present ($FW)"; return 0; }
	command -v zstd >/dev/null || { say "zstd missing (apk add zstd)"; return 1; }
	RUN=$(ls /media/*/NVIDIA-Linux-x86_64-$VER.run /media/*/*/NVIDIA-Linux-x86_64-$VER.run 2>/dev/null | head -1)
	mkdir -p "$FW"
	python3 -I "$HERE/nvrs/mu_nvrs_fw.py" --out "$FW" ${RUN:+--run "$RUN"}
}

nodes() {	# stock names onto nvidia_rs's nodes (same major:minor), the way nvdriver's bind_dev_nodes.sh does with bind mounts
	mdev -s 2>/dev/null || true
	i=0; until [ -c /dev/nvidia-rs-rmapi-ctl ] || [ $i -ge 30 ]; do sleep 1; i=$((i+1)); mdev -s 2>/dev/null || true; done
	[ -c /dev/nvidia-rs-rmapi-ctl ] || { say "no /dev/nvidia-rs-rmapi-ctl after 30 s"; return 1; }
	mk() { [ -c "$1" ] || return 0; mm=$(stat -c '%t %T' "$1"); rm -f "$2"; mknod -m 0666 "$2" c $((0x${mm% *})) $((0x${mm#* })); }
	mk /dev/nvidia-rs-rmapi-ctl /dev/nvidiactl
	for g in /dev/nvidia-rs-rmapi-gpu[0-9]*; do [ -c "$g" ] && mk "$g" "/dev/nvidia${g##*gpu}"; done
	mk /dev/nvidia-rs-uvm /dev/nvidia-uvm
	mk /dev/nvidia-rs-modeset /dev/nvidia-modeset
	chmod 0666 /dev/nvidia-rs-* 2>/dev/null
	ls /dev/nvidia* | tr '\n' ' '; echo
}

do_load() {
	T=$(targets); [ -n "$T" ] || { say "no pre-GSP NVIDIA card to take"; return 0; }
	fw_ok || { say "no firmware in $FW (run: mu_nvrs.sh fw)"; return 1; }
	lsmod | grep -q '^nvidia_rs ' && { say "nvidia_rs already loaded"; nodes; return; }
	printf '%s' "$FW" > /sys/module/firmware_class/parameters/path
	for b in $T; do d=$(drv "$b"); [ "$d" = none ] || { say "$b: unbinding $d"; echo "$b" > "/sys/bus/pci/drivers/$d/unbind"; }; done
	L=$(echo $T | tr ' ' ',')
	say "modprobe nvidia_rs pci_target=$L runtime_engines=1"
	modprobe nvidia_rs pci_target="$L" runtime_engines=1 || { say "modprobe failed; dmesg:"; dmesg | grep -iE 'nvidia_rs|nv_rs' | tail -15; return 1; }
	nodes
	for b in $T; do say "$b -> $(drv "$b")"; done
	dmesg | grep -iE 'nvidia_rs|nv_rs' | tail -6
}

do_unload() {
	rm -f /dev/nvidiactl /dev/nvidia[0-9]* /dev/nvidia-uvm /dev/nvidia-modeset
	for m in nvidia_rs_drm nvidia_rs_modeset nvidia_rs_peermem nvidia_rs; do lsmod | grep -q "^$m " && rmmod "$m"; done
	for b in $(targets); do [ "$(drv "$b")" = none ] && echo "$b" > /sys/bus/pci/drivers_probe; say "$b -> $(drv "$b")"; done
}

do_status() {
	for d in /sys/bus/pci/devices/*; do
		[ "$(cat "$d/vendor")" = 0x10de ] || continue
		case $(cat "$d/class") in 0x03*) ;; *) continue ;; esac
		b=$(basename "$d"); echo "$b id $(cat "$d/device") boot_vga=$(cat "$d/boot_vga" 2>/dev/null || echo -) driver=$(drv "$b")"
	done
	echo "target: $(targets 2>/dev/null)"
	fw_ok && echo "firmware: $FW/nvidia-rs/$VER ok" || echo "firmware: missing (mu_nvrs.sh fw)"
	echo "module: $(lsmod | grep -c '^nvidia_rs ') loaded; $(modinfo -F vermagic nvidia_rs 2>/dev/null | cut -d' ' -f1) vs kernel $(uname -r)"
	echo "nodes: $(ls /dev/nvidia* 2>/dev/null | tr '\n' ' ')"
}

case "${1:-status}" in
	status) do_status ;;
	fw) do_fw ;;
	load) do_load ;;
	unload) do_unload ;;
	auto)
		grep -q "mu.cuda=1" /proc/cmdline && exit 0	# the CUDA profile (mu_cuda.sh) owns the card this boot
		mkdir -p "$HERE/reports"
		{ echo "== $(date '+%F %T') auto"; T=$(targets); if [ -z "$T" ]; then say "no pre-GSP NVIDIA card; nothing to do"; else do_fw && do_load; fi; } >> "$HERE/reports/nvrs.log" 2>&1 ;;
	*) sed -n '2,14p' "$0"; exit 1 ;;
esac
