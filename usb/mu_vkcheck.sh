#!/bin/sh
# mu_vkcheck.sh: does this PC have a real Vulkan GPU? (Dan 12/09: "peeps might have older intel graphics")
# The DEK menu and every game run through fsrvk, a Vulkan player. GPUs with no Vulkan driver (Intel Ironlake / Sandy Bridge
# and older, e.g. the Latitude E6410's 0x0046) make it abort, and the screen stayed black. Exit 0 = Vulkan GPU found, 1 = none.
# A software rasterizer (llvmpipe/lavapipe, deviceType CPU) does not count. The stick moves between PCs, so the answer is
# worked out once per boot (kept in /run/mu-vk) and logged once per host in <kit>/reports/vk.tsv. MU_VK=0|1 forces it.
M=$(cd "$(dirname "$0")" && pwd); C=/run/mu-vk
if [ -n "${MU_VK:-}" ]; then [ "$MU_VK" = 1 ]; exit; fi
if [ ! -s "$C" ]; then
	# 1st: ask fsrvk itself ("info": device list, no screen). vulkaninfo --summary crashes on some GPUs before naming them
	# (Inspiron 5555 A8-7410 / RADV KABINI: vkGetPhysicalDeviceDisplayPlanePropertiesKHR -> OUT_OF_HOST_MEMORY, 12/10)
	# and fsrvk never uses that display query, so its answer is the one that matters for the menu and games.
	g=; F="$M/fsr/fsrvk"
	[ -x "$F" ] && g=$(cd "$M/fsr" && LD_LIBRARY_PATH="$M/fsr" timeout 20 ./fsrvk llvmpipe /tmp info 2>/dev/null | sed -n 's/^DEVICE //p; s/^other device: //p' | sed 's/ api [0-9.]*$//' | grep -viE 'llvmpipe|lavapipe|swiftshader' | head -1)
	if [ -z "$g" ] && command -v vulkaninfo >/dev/null 2>&1; then
		g=$(timeout 20 vulkaninfo --summary 2>/dev/null | awk -F'= ' '/deviceType/{t=$2} /deviceName/{if (t !~ /CPU/) {print $2; exit}}')
	fi
	if [ -n "$g" ]; then r="yes $g"; else r="no vulkan GPU (fsrvk info and vulkaninfo found none)"; fi
	echo "$r" > "$C" 2>/dev/null
	h=$(hostname); mkdir -p "$M/reports"
	grep -qs "	$h	" "$M/reports/vk.tsv" || printf '%s\t%s\t%s\n' "$(date '+%FT%T')" "$h" "$r" >> "$M/reports/vk.tsv" 2>/dev/null
fi
[ "${1:-}" = -v ] && cat "$C"
# -g: the device name to hand fsrvk (it matches by substring), exit 1 if none: AMD (RADV), Intel, else the full name
if [ "${1:-}" = -g ]; then n=$(sed -n 's/^yes //p' "$C" 2>/dev/null); [ -n "$n" ] || exit 1
	case $n in *RADV*|AMD*|*Radeon*) echo AMD ;; *Intel*) echo Intel ;; *) echo "$n" ;; esac; exit 0; fi
grep -q '^yes' "$C" 2>/dev/null
