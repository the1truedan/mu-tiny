#!/bin/sh
# P106 "crypto card" first light on a mu-tiny node (Dan 12/12). Run as root after the card is in and the node booted.
# Same chip as the Quadro P2000 (GP106), so it uses the P2000 path: no NVIDIA driver, nouveau + Mesa rusticl.
# Read-only checks + one OpenCL matmul (usb/mu_cl_probe.py). Aborts the matmul at 85 C. Changes nothing on disk.
MU=${MU:-/media/mudata/mu}
echo "== 1. card on the bus (P106-100 = 10de:1c07, P106-090 = 10de:1c09)"
lspci -nn | grep -iE '10de:' || { echo "NO NVIDIA DEVICE: reseat card/riser, check the riser's USB cable and its power"; exit 1; }
for d in $(lspci -D -d 10de: | awk '/VGA|3D/{print $1}'); do
  echo "-- $d driver: $(basename "$(readlink /sys/bus/pci/devices/$d/driver)" 2>/dev/null)"
  lspci -vv -s "$d" 2>/dev/null | grep -E 'LnkCap:|LnkSta:' | sed 's/^\s*/   /' | cut -c1-90   # an x1 riser shows Width x1
done
echo "== 2. nouveau + firmware"
lsmod | grep -q '^nouveau' && echo "nouveau loaded" || echo "nouveau NOT loaded (modprobe nouveau)"
ls /lib/firmware/nvidia/gp106 >/dev/null 2>&1 && echo "gp106 firmware present" || echo "gp106 firmware MISSING (linux-firmware-nvidia): no acceleration"
dmesg | grep -iE 'nouveau.*(gp106|fault|error|timeout|firmware|secboot|acr)' | tail -8 | cut -c1-150
echo "== 3. temps + power before load"
for h in /sys/class/drm/card*/device/hwmon/hwmon*; do [ -e $h/temp1_input ] && echo "$(basename $(readlink -f $h/../..)) temp=$(( $(cat $h/temp1_input)/1000 ))C power=$(cat $h/power1_input 2>/dev/null)uW fan=$(cat $h/fan1_input 2>/dev/null)"; done
echo "== 4. OpenCL matmul (rusticl), 85 C abort"
( while sleep 2; do for t in /sys/class/drm/card*/device/hwmon/hwmon*/temp1_input; do v=$(cat $t 2>/dev/null) && [ $((v/1000)) -ge 85 ] && { echo "TEMP_ABORT $((v/1000))C"; pkill -f '[m]u_cl_probe'; }; done; done ) & W=$!
RUSTICL_ENABLE=nouveau timeout 300 python3 -I $MU/mu_cl_probe.py 2>&1 | tail -6 | cut -c1-220
kill $W 2>/dev/null
echo "== 5. temps after"
for t in /sys/class/drm/card*/device/hwmon/hwmon*/temp1_input; do echo "temp=$(( $(cat $t)/1000 ))C"; done
echo "P2000 reference (README, v0.1.0): matmul 99.5 GFLOPS. Pascal on nouveau stays at boot clocks (no reclocking), so expect near that, not mining-spec numbers."
echo P106_FIRST_LIGHT_DONE
