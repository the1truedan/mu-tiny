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
TTY=/dev/stdout; [ "${1:-}" = --boot ] && { TTY=/dev/tty1; chvt 1 2>/dev/null; sleep 8; }	# let DHCP settle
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
ip4=$(ip -4 -o addr show scope global | awk '{print $2" "$4; exit}')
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
fi

# --- Screen: C64 blue, block letters
B="\033[44m\033[1;96m"; R="\033[0m"
big() {	# 5-row block font, each pixel two cells wide
	for row in 1 2 3 4 5; do printf '%b  ' "$B"; for ch in $(echo "$1" | sed 's/./& /g'); do
		case "$ch$row" in
			P1|D1) p="1111 " ;; P2|D2|D3|D4|W1|W2|N1|N5|W5) p="1   1" ;; P3) p="1111 " ;; P4|P5) p="1    " ;;
			W3|N3) p="1 1 1" ;; W4) p="11 11" ;; N2) p="11  1" ;; N4) p="1  11" ;; D5) p="1111 " ;;
			E1|E5) p="11111" ;; E2|E4) p="1    " ;; E3) p="1111 " ;; O1|O5) p=" 111 " ;; O2|O3|O4) p="1   1" ;;
			T1) p="11111" ;; T*) p="  1  " ;; *) p="     " ;;
		esac
		printf '%s  ' "$(echo "$p" | sed 's/1/██/g; s/ /  /g')"
	done; printf '%b\n' "$R"; done
}
{
	printf '\033[2J\033[H%b' "$B"
	printf '\n    **** M.U.T.I.N.Y. V0.1 ****  µ'"'"'S ¬ Q'"'"'B'"'"'N'"'"'R  ·  NET E8    \n'
	printf '    %s\n    %s\n\n' "$(sed -n 's/^make=//p' /etc/mu-node) $(sed -n 's/^model=//p' /etc/mu-node)" "$(hostname)"
	printf '%s' "$lines" | sed 's/^/    /'
	printf '%b\n' "$R"
	if [ -z "$fail" ]; then
		big PWNED; echo
		[ -n "$bonus" ] && printf '%b    BONUS PWNED:%s %b\n' "$B" "$bonus" "$R"
		printf '%b\n    ALL YOUR HARDWARE ARE BELONG TO US.  MOTHBALLED UNIT, NOW NETWORKED YIELD.\n\n    READY.%b\n' "$B" "$R"
	else
		big NOT; echo
		printf '%b    MISSING:%s   (see lines marked --)\n\n    READY.%b\n' "$B" "$fail" "$R"
	fi
} > "$TTY" 2>/dev/null

# --- Report on the USB
mkdir -p "$HERE/reports" 2>/dev/null && {
	cat /etc/mu-node 2>/dev/null; date '+%F %T'; printf '%s' "$lines"
	echo "RESULT $([ -z "$fail" ] && echo PWNED || echo "NOT PWNED:$fail")$bonus"
} > "$HERE/reports/$(hostname).txt"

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
