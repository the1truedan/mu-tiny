#!/bin/sh
# 10 min soak of NvBoost=1 on the Asus GT 745M (Dan 12/02): matmul check + FSR 3.1 + FSR 1 NES 1440x1080 in a loop, 85 C abort.
K=/media/mudata/mu/fsr; D=$(grep -l 0x10de /sys/bus/pci/devices/*/vendor | while read v; do d=${v%/vendor}; grep -q "^0x03" $d/class && basename $d; done | head -1); [ -n "$D" ] || { echo "NO_NVIDIA_GPU"; exit 3; }; P=/sys/kernel/debug/dri/$D/pstate; echo "GPU at $D"; END=$(( $(date +%s) + 600 )); d0=$(dmesg | wc -l)
tmp() { for t in /sys/class/drm/card*/device/hwmon/hwmon*/temp1_input; do v=$(cat $t 2>/dev/null) && echo $((v/1000)); done | head -1; }
echo on > /sys/bus/pci/devices/$D/power/control; echo 0f > $P; grep AC $P
i=0 bad=0 tmax=0
while [ $(date +%s) -lt $END ]; do i=$((i+1))
  r=$(su dtm -c "cd ~/mu; RUSTICL_ENABLE=nouveau timeout 200 python3 mu_cl_kernels.py 1024" 2>&1 | grep tiled16); echo "$r" | grep -q '"ok": true' && ! echo "$r" | grep -q '"ok": false' || { bad=$((bad+1)); echo "WRONG $i: $r"; }
  for u in 3 1; do f=$(env HOME=/root LD_LIBRARY_PATH=$K SPV=$K/spv XDG_RUNTIME_DIR=/tmp FONT=$K/font8x8.bin NOPANEL=1 MUTE=1 NOSTATS=1 UP=$u FRAMES=900 NOPACE=1 VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nouveau_icd.x86_64.json timeout 120 $K/fsrvk NVK /tmp play $K/emu/nestopia_libretro.so $K/emu/MUTINY.NES 1440 1080 60 2>&1 | grep -a "^PLAY|" | cut -d"|" -f5,7,9); [ -n "$f" ] || { bad=$((bad+1)); f="NO_RESULT"; }; echo "$i UP$u $f"; done
  t=$(tmp); [ "${t:-0}" -gt $tmax ] && tmax=$t; echo "$i temp ${t}C $(grep AC $P)"; [ "${t:-0}" -ge 85 ] && { echo TEMP_ABORT; break; }
done
echo "SOAK loops $i bad $bad tmax ${tmax}C"; echo "new nouveau dmesg lines:"; dmesg | tail -n +$((d0+1)) | grep -i nouveau | cut -c1-150 | head -8; echo SOAKDONE
