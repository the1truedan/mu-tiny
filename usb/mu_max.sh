#!/bin/sh
# mu_max.sh: force-wake, power max (Dan 11/30 "power max, top tdp, no sleep flag"). Runs at boot before mu_pwned.sh
# while the stick holds the flag file <usb>/mu/nosleep (setup creates it; delete it to let the node idle again).
# Only levels the firmware or driver itself declares are used; nothing is pushed past spec, thermal throttling stays on.
#   CPU    every core on the "performance" governor; intel_pstate turbo on
#   RAPL   Intel package power limit raised to the firmware's own declared max, never lowered (that's "top TDP")
#   GPU    every GPU held awake (PCI runtime PM off), so no sleep and wake between jobs
#          nouveau: top pstate (0f on Kepler). NOT NvBoost: on the Asus GT 745M, NvBoost=2 reached 1045 MHz but 4 of 6
#          matmuls came back wrong at 38 C (11/30), so boost stays off: 836 MHz was correct every run.
#          i915: minimum GPU clock = its max (RP0). amdgpu: performance level "high", power cap at its max.
#   SCREEN console never blanks (the PWNED screen stays up)
# Alpine has no lid/suspend handler (acpid only maps the power button to poweroff), so the box never sleeps by itself.
HERE=$(cd "$(dirname "$0")" && pwd)
[ -f "$HERE/mu_stats.sh" ] && sh "$HERE/mu_stats.sh"   # fleet stats exporter, every boot, even without nosleep
[ -f "$HERE/nosleep" ] || [ "${1:-}" = --force ] || exit 0
w() { [ -w "$1" ] && { echo "$2" > "$1"; } 2>/dev/null; }

for g in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_governor; do
	grep -qw performance "${g%/*}/scaling_available_governors" 2>/dev/null && w "$g" performance
done
w /sys/devices/system/cpu/intel_pstate/no_turbo 0

for z in /sys/class/powercap/intel-rapl:[0-9]; do
	for c in 0 1; do m=$(cat "$z/constraint_${c}_max_power_uw" 2>/dev/null)
		cur=$(cat "$z/constraint_${c}_power_limit_uw" 2>/dev/null)	# raise only: Asus firmware already sets PL1 25 W over a 15 W "max"
		[ "${m:-0}" -gt "${cur:-0}" ] && w "$z/constraint_${c}_power_limit_uw" "$m"; done
done

for d in /sys/bus/pci/devices/*; do
	case "$(cat "$d/class")" in 0x03*) w "$d/power/control" on ;; esac
done
grep -q ' /sys/kernel/debug ' /proc/mounts || mount -t debugfs none /sys/kernel/debug 2>/dev/null
for p in /sys/kernel/debug/dri/*/pstate; do
	[ -f "$p" ] && [ "$(grep -cE '^[0-9a-f]{2}:' "$p")" -gt 1 ] || continue
	w "$p" "$(grep -oE '^[0-9a-f]{2}:' "$p" | tail -1 | tr -d :)"
done
for c in /sys/class/drm/card[0-9]; do
	[ -f "$c/gt_RP0_freq_mhz" ] && w "$c/gt_min_freq_mhz" "$(cat "$c/gt_RP0_freq_mhz")"
	w "$c/device/power_dpm_force_performance_level" high
	for h in "$c"/device/hwmon/hwmon*; do m=$(cat "$h/power1_cap_max" 2>/dev/null); [ -n "$m" ] && w "$h/power1_cap" "$m"; done
done

setterm --blank 0 --powerdown 0 > /dev/tty1 2>/dev/null || printf '\033[9;0]\033[14;0]' > /dev/tty1 2>/dev/null
w /sys/module/kernel/parameters/consoleblank 0
echo "mu_max: governor=$(cat /sys/devices/system/cpu/cpu0/cpufreq/scaling_governor 2>/dev/null) rapl_pl1=$(( $(cat /sys/class/powercap/intel-rapl:0/constraint_0_power_limit_uw 2>/dev/null || echo 0) / 1000000 ))W gpus_awake=$(for d in /sys/bus/pci/devices/*; do case "$(cat $d/class)" in 0x03*) printf '%s ' "$(cat $d/power/runtime_status)";; esac; done)"
