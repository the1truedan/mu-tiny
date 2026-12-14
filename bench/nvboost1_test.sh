#!/bin/sh
# NvBoost=1 test on the Asus GT 745M (Dan 12/02). Run as root. Baseline, reload with boost 1, 6 matmul checks + FSR, revert on any wrong result.
K=/media/mudata/mu/fsr; D=$(grep -l 0x10de /sys/bus/pci/devices/*/vendor | while read v; do d=${v%/vendor}; grep -q "^0x03" $d/class && basename $d; done | head -1); [ -n "$D" ] || { echo "NO_NVIDIA_GPU"; exit 3; }; P=/sys/kernel/debug/dri/$D/pstate; echo "GPU at $D"
clk() { grep AC $P; for t in /sys/class/drm/card*/device/hwmon/hwmon*/temp1_input; do v=$(cat $t 2>/dev/null) && echo "temp=$((v/1000))C"; done; }
mm() { su dtm -c "cd ~/mu; RUSTICL_ENABLE=nouveau timeout 200 python3 mu_cl_kernels.py 1024" 2>&1 | grep -E tiled16 | cut -c1-170; }
fsr() { for u in 1 3; do env HOME=/root LD_LIBRARY_PATH=$K SPV=$K/spv XDG_RUNTIME_DIR=/tmp FONT=$K/font8x8.bin NOPANEL=1 MUTE=1 NOSTATS=1 UP=$u FRAMES=600 NOPACE=1 VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json timeout 120 $K/fsrvk NVK /tmp play $K/emu/nestopia_libretro.so $K/emu/MUTINY.NES 1440 1080 60 2>&1 | grep -a "^PLAY|" | cut -d"|" -f5,7,8,9,10; done; }
up() { echo on > /sys/bus/pci/devices/$D/power/control; sleep 1; echo 0f > $P; }
( while sleep 2; do for t in /sys/class/drm/card*/device/hwmon/hwmon*/temp1_input; do v=$(cat $t 2>/dev/null) && [ $((v/1000)) -ge 85 ] && { echo "TEMP_ABORT $((v/1000))C"; pkill -f mu_cl_kernels; pkill -x fsrvk; }; done; done ) & W=$!
echo "== BASELINE (config $(cat /sys/module/nouveau/parameters/config))"; up; clk; mm; mm; fsr; clk
echo "== RELOAD NvBoost=1"; timeout 40 rmmod nouveau && timeout 60 modprobe nouveau config=NvBoost=1 && echo RELOAD_OK; sleep 3; up; cat $P; clk
bad=0; for i in 1 2 3 4 5 6; do r=$(mm); echo "run $i: $r"; { echo "$r" | grep -q '"ok": true' && ! echo "$r" | grep -q '"ok": false'; } || bad=$((bad+1)); done; echo "WRONG_OR_MISSING $bad/6"
[ $bad -eq 0 ] && fsr; clk; dmesg | grep -iE "nouveau.*(fault|error|timeout|hang)" | tail -3 | cut -c1-140
if [ $bad -gt 0 ]; then echo "== REVERT"; timeout 40 rmmod nouveau && timeout 60 modprobe nouveau && up && echo REVERTED; clk; fi
kill $W; echo ALLDONE
