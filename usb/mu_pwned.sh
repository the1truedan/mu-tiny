#!/bin/sh
# mu_pwned.sh: µ's ¬ Q'B'N'R hardware-access test (Dan 11/29). Same USB in every old laptop; after boot it checks
# CPU, RAM, disks, network and every GPU, then puts a C64-style screen on the console:
#   PWNED                    = full hardware access (all CPUs, every disk readable, DHCP, every GPU driver-bound + DRM node)
#   PWNED+INTEL/AMD/NVIDIA   = bonus: real compute on that GPU (OpenCL matmul on the card, checked against numpy)
#   +VULKAN                  = the GPU answers Vulkan but OpenCL compute did not run (older Intel Gen7, etc.)
# On full access it plays a short off-key chiptune on the PC speaker (original jingle, not the Zero Wing tune).
# A report per machine is saved on the USB: <usb>/mu/reports/<hostname>.txt, so one stick collects the whole pile.
# Run:  doas sh /media/usb/mu/mu_pwned.sh        (boot hook: /etc/local.d/mu-pwned.start runs it with --boot)
HERE=$(cd "$(dirname "$0")" && pwd)
TTY=/dev/stdout; [ "${1:-}" = --boot ] && { TTY=/dev/tty1; chvt 1 2>/dev/null; i=0; until ip -4 -o addr show scope global 2>/dev/null | grep -q inet || [ $i -ge 16 ]; do sleep .5; i=$((i + 1)); done; }	# DHCP: wait for an address, at most 8 s (Dan 12/02 "quick")
fail=""; bonus=""; lines=""
add() { lines="$lines$1
"; }

# --- CPU: every present core online
pres=$(awk -F- '{print ($2==""?1:$2+1)}' /sys/devices/system/cpu/present); on=$(nproc)
[ "$on" -ge "$pres" ] && add "CPU  OK   $on/$pres cores  $(sed -n 's/^cpu=//p' /etc/mu-node 2>/dev/null)" || { add "CPU  --   $on/$pres cores"; fail="$fail cpu"; }
add "RAM  OK   $(awk '/MemTotal/{printf "%d MB", $2/1024}' /proc/meminfo)"

# --- Disks: first sector of every fixed disk reads (read-only)
nd=0
for b in /sys/block/*; do n=${b##*/}
	case "$n" in loop*|ram*|zram*|sr*|fd*|dm-*|md*) continue ;; esac
	[ "$(cat "$b/removable")" = 1 ] && continue
	nd=$((nd+1)); sz=$(awk '{printf "%dG", $1*512/1e9}' "$b/size")
	if dd if=/dev/"$n" of=/dev/null bs=512 count=1 2>/dev/null; then add "DISK OK   $n $sz"; else add "DISK --   $n $sz unreadable"; fail="$fail disk"; fi
done
[ "$nd" = 0 ] && add "DISK ..   none fitted"

# --- Network: DHCP address
ip4=$(ip -4 -o addr show scope global | awk '$2 !~ /^(docker|br-|veth|virbr|lo)/ {print $2" "$4; exit}')	# docker0 is not a network (12/06 offline VM said NET OK)
[ -n "$ip4" ] && add "NET  OK   $ip4" || { add "NET  --   no DHCP address"; fail="$fail net"; }

# --- GPUs: driver bound + DRM render node
ng=0
for d in /sys/bus/pci/devices/*; do
	case "$(cat "$d/class")" in 0x03*) ;; *) continue ;; esac
	ng=$((ng+1))
	case "$(cat "$d/vendor")" in 0x8086) v=INTEL ;; 0x10de) v=NVIDIA ;; 0x1002) v=AMD ;; *) v=OTHER ;; esac
	drv=$(basename "$(readlink "$d/driver" 2>/dev/null)" 2>/dev/null)
	if [ -n "$drv" ] && ls "$d"/drm/renderD* >/dev/null 2>&1; then add "GPU  OK   $v ${d##*/} driver $drv"
	else add "GPU  --   $v ${d##*/} ${drv:-no driver}${drv:+, no render node}"; fail="$fail gpu"; fi
done
[ "$ng" = 0 ] && add "GPU  ..   none found"

# --- nouveau reclock: Kepler/Maxwell1 boot at the slowest level; step each card to its top level before the matmul.
# Measured 11/30 on the Asus GT 745M (Kepler NVE7): 07 0.5 -> 0a 0.9 -> 0f 1.0 GFLOPS, stable, result still matched numpy.
# Cards that list one level or none (Pascal and newer on nouveau) are left alone. Worst case is a GPU hang until reboot.
grep -q ' /sys/kernel/debug ' /proc/mounts || mount -t debugfs none /sys/kernel/debug 2>/dev/null
for p in /sys/kernel/debug/dri/*/pstate; do
	[ -f "$p" ] && [ "$(grep -cE '^[0-9a-f]{2}:' "$p")" -gt 1 ] || continue
	echo "$(grep -oE '^[0-9a-f]{2}:' "$p" | tail -1 | tr -d :)" > "$p" 2>/dev/null
done

# --- Bonus: real compute per vendor (OpenCL on the card), else Vulkan answer
if [ "$ng" -gt 0 ] && command -v python3 >/dev/null; then
	out=$(timeout 120 python3 "$HERE/mu_cl_probe.py" 2>/dev/null)
	for v in INTEL AMD NVIDIA; do
		r=$(echo "$out" | grep "\"vendor\": \"$v\"" | grep '"ok": true' | head -1)
		[ -n "$r" ] && { g=$(echo "$r" | sed -nE 's/.*"gflops": ([0-9.]+).*/\1/p'); bonus="$bonus +$v"; add "CMPT OK   $v OpenCL matmul $g GFLOPS ($(echo "$r" | sed -nE 's/.*"name": "([^"]*)".*/\1/p'))"; }
	done
	if command -v vulkaninfo >/dev/null; then
		vk=$(vulkaninfo --summary 2>/dev/null | awk -F'= ' '/deviceType/{t=$2} /vendorID/{v=$2} /deviceName/{if (t !~ /CPU/) print v" "$2}')
		for v in INTEL AMD NVIDIA; do
			case "$v" in INTEL) id=0x8086 ;; AMD) id=0x1002 ;; NVIDIA) id=0x10de ;; esac
			case "$bonus" in *"$v"*) continue ;; esac
			echo "$vk" | grep -qi "^$id" && { bonus="$bonus +$v(VK)"; add "CMPT ..   $v Vulkan only: $(echo "$vk" | grep -i "^$id" | head -1 | cut -d' ' -f2-)"; }
		done
	fi
	# clocks the card ran the matmul at (nouveau pstate "AC" line) + VRAM size from the kernel log
	for p in /sys/kernel/debug/dri/*/pstate; do
		[ -f "$p" ] && [ "$(grep -cE '^[0-9a-f]{2}:' "$p")" -gt 1 ] || continue
		lv=$(sed -nE 's/^([0-9a-f]{2}):.*\*.*/\1/p' "$p"); ac=$(sed -nE 's/^AC: core ([0-9]+) MHz memory ([0-9]+) MHz.*/core \1 MHz, mem \2 MHz/p' "$p")
		vr=$(dmesg 2>/dev/null | sed -nE 's/.*nouveau.*(fb|FB): ([0-9]+ MiB[^,]*).*/\2/p' | tail -1)
		l="CLK  OK   NVIDIA level ${lv:-?}: ${ac:-idle}${vr:+, VRAM $vr}"	# one card shows under several dri/ dirs
		case "$lines" in *"$l"*) ;; *) add "$l" ;; esac
	done
fi

# --- Screen: C64 blue, block letters
B="\033[44m\033[1;96m"; R="\033[0m"
# Big console font on the boot screen (Terminus bold: 32 px on 1600+ wide panels, 24 px below), then size the letters
# to the console: 3 cells x 2 rows per pixel when it fits (1080p: 120x33), else 2 x 1.
FW=2 FH=1
if [ "$TTY" = /dev/tty1 ]; then
	pw=$(cut -d, -f1 /sys/class/graphics/fb0/virtual_size 2>/dev/null)
	f=ter-v32b	# biggest Terminus on every panel (Dan 12/02 "big stats"): Acer 1366x768 -> 85x24
	setfont -C /dev/tty1 "$f" 2>/dev/null
	set -- $(stty size < /dev/tty1 2>/dev/null); rows=${1:-25}; cols=${2:-80}
	[ "$cols" -ge 92 ] && { FW=3; [ "$rows" -ge 32 ] && FH=2; }
fi
PX=$(printf "%${FW}s" | sed 's/ /█/g'); SP=$(printf "%${FW}s")
big() {	# 5-row block font, each pixel FW cells wide and FH rows tall
	for row in 1 2 3 4 5; do for h in $(seq "$FH"); do printf '%b  ' "$B"; for ch in $(echo "$1" | sed 's/./& /g'); do
		case "$ch$row" in
			P1|D1) p="1111 " ;; P2|D2|D3|D4|W1|W2|N1|N5|W5) p="1   1" ;; P3) p="1111 " ;; P4|P5) p="1    " ;;
			W3|N3) p="1 1 1" ;; W4) p="11 11" ;; N2) p="11  1" ;; N4) p="1  11" ;; D5) p="1111 " ;;
			E1|E5) p="11111" ;; E2|E4) p="1    " ;; E3) p="1111 " ;; O1|O5) p=" 111 " ;; O2|O3|O4) p="1   1" ;;
			T1) p="11111" ;; T*) p="  1  " ;; *) p="     " ;;
		esac
		printf '%s  ' "$(echo "$p" | sed "s/1/$PX/g; s/ /$SP/g")"
	done; printf '%b\n' "$R"; done; done
}
FSRTAG=""; PLAYTAG=""; [ -f "$HERE/fsr/emu/MUTINY.NES" ] && PLAYTAG="SHIFT+1 NES  2 SMS  3 GENESIS  4 SNES  F FREEDOOM  C DISC  M MENU   (ESC QUITS, F11 MUTES)"; [ -x "$HERE/fsr/fsrvk" ] && [ -r /sys/class/graphics/fb0/virtual_size ] && FSRTAG=" - FSR 3.1 ON, $(tr , X < /sys/class/graphics/fb0/virtual_size)"
{
	printf '\033[2J\033[H%b' "$B"
	printf '\n    **** M.U.T.I.N.Y. V0.1 ****  µ'"'"'S ¬ Q'"'"'B'"'"'N'"'"'R  ·  NET E8    \n'
	printf '    %s\n    %s\n\n' "$(sed -n 's/^make=//p' /etc/mu-node) $(sed -n 's/^model=//p' /etc/mu-node)" "$(hostname)"
	printf '%s' "$lines" | sed 's/^/    /'
	printf '%b\n' "$R"
	if [ -z "$fail" ]; then
		big PWNED; echo
		[ -n "$bonus" ] && printf '%b    BONUS PWNED:%s %b\n' "$B" "$bonus" "$R"
		printf '%b\n    ALL UR MOTH-BALLED UNITS BELONG TO µS.  (µS = MICROSECONDS. NOW NETWORKED YIELD.)\n\n    PRESS SHIFT+D FOR THE GPU DEMO%s.  ESC STOPS IT.\n    %s\n\n    READY.%b\n' "$B" "$FSRTAG" "$PLAYTAG" "$R"
	else
		big NOT; echo
		printf '%b    MISSING:%s   (see lines marked --)\n\n    READY.%b\n' "$B" "$fail" "$R"
	fi
} > "$TTY" 2>/dev/null
T0=$(cut -d" " -f1 /proc/uptime | tr -d .)	# screen drawn (centiseconds)

# --- Report on the USB
mkdir -p "$HERE/reports" 2>/dev/null && {
	cat /etc/mu-node 2>/dev/null; date '+%F %T'; printf '%s' "$lines"
	echo "RESULT $([ -z "$fail" ] && echo PWNED || echo "NOT PWNED:$fail")$bonus"
} > "$HERE/reports/$(hostname).txt"
# the boot screen itself as text (/dev/vcsu1 = tty1 in UTF-32, so the block letters survive), next to the report
if [ "$TTY" = /dev/tty1 ] && [ -r /dev/vcsu1 ] && command -v python3 >/dev/null; then
	python3 -c 'import sys; s=open("/dev/vcsu1","rb").read().decode("utf-32-le"); w=int(sys.argv[1])
L=[s[i:i+w].rstrip() for i in range(0,len(s),w)]
while L and not L[-1]: L.pop()
print("\n".join(L))' "$(stty size < /dev/tty1 | cut -d' ' -f2)" > "$HERE/reports/$(hostname).screen.txt" 2>/dev/null
fi

# --- Off-key chiptune on full access (PC speaker; one play per run, nothing scheduled)
if [ -z "$fail" ] && command -v beep >/dev/null; then
	modprobe pcspkr 2>/dev/null
	set -- 523 659 784 1046 0 784 1046 1175 1568	# nodent:allow (note frequencies, not a phone number)
	args=""; for f in "$@"; do
		[ "$f" = 0 ] && { args="$args -n -f 1 -l 90"; continue; }
		off=$(( ($(od -An -N1 -tu1 /dev/urandom) % 61) - 30 ))	# up to ±30 Hz off key
		args="$args -n -f $((f+off)) -l 110"
	done
	beep ${args# -n} 2>/dev/null
fi
echo "RESULT $([ -z "$fail" ] && echo PWNED || echo "NOT PWNED:$fail")$bonus  report: $HERE/reports/$(hostname).txt"
# boot: hold the stats 4.20 s from when they were drawn, then mu_cube.sh shows the bitmap (Dan 12/02)
[ "$TTY" = /dev/tty1 ] && { left=$((420 - $(cut -d" " -f1 /proc/uptime | tr -d .) + T0)); [ $left -gt 0 ] && sleep $((left / 100)).$(printf %02d $((left % 100))); }
