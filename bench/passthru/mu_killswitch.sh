#!/bin/sh
# mu_killswitch.sh: thermal/power killswitch for the GPU passthrough lab on the ML350 (Dan 12/12). Run as root on the HOST.
# Reads in-band IPMI (/dev/ipmi0, no network, no password): total watts, inlet, CPU, PSU and all 8 PCIe slot zones.
# Also the guest's GPU temp (guest writes "GPU <temp_C> <watts>" lines to a QEMU serial file) or, after the handoff,
# nouveau's hwmon temp on the host. Three stages, each only if the previous one did not cool things:
#   1 kill -9 the VM (no teardown, which is also the handoff move)
#   2 calm the card: restore its reset method and reset it (back to boot clocks) + kill host compute (KILL_PATTERN)
#   3 ACPI power-off of the server (ipmitool chassis power soft)
# DRY=1 logs the actions without doing them. Env overrides: thresholds below, BDF, VMPID_FILE, GUEST_TEL, KILL_PATTERN, LOG.
BDF=${BDF:-}; VMPID_FILE=${VMPID_FILE:-/run/mu-vm.pid}; GUEST_TEL=${GUEST_TEL:-/run/mu-vm.tel}; KILL_PATTERN=${KILL_PATTERN:-}
LOG=${LOG:-/media/mustore/passthru/killswitch.log}; DRY=${DRY:-0}; EVERY=${EVERY:-2}
GPU_MAX=${GPU_MAX:-83}          # C, P106/P2000 throttle point
GPU_STALE=${GPU_STALE:-20}      # s without guest GPU telemetry while the VM runs = trip (guest hung or lying)
PCIZONE_MAX=${PCIZONE_MAX:-65}  # C, hottest of iLO "PCI n Zone"
CPU_MAX=${CPU_MAX:-85}; INLET_MAX=${INLET_MAX:-35}; PSU_TEMP_MAX=${PSU_TEMP_MAX:-65}
WATTS_MAX=${WATTS_MAX:-425}     # W, 85% of the single 500 W PSU
COOL_WAIT=${COOL_WAIT:-30}      # s to wait after a stage before escalating
mkdir -p "$(dirname "$LOG")"
log() { echo "$(date +%T) $*" | tee -a "$LOG"; }
act() { if [ "$DRY" = 1 ]; then log "DRY would: $*"; else log "DO: $*"; sh -c "$*" >>"$LOG" 2>&1; fi; }
sens() {   # sets W INLET CPU PCIZ PSUT
  W=$(ipmitool dcmi power reading 2>/dev/null | awk '/Instantaneous/{print $(NF-1)}')
  ipmitool sdr type Temperature 2>/dev/null > /tmp/.ks_sdr
  t() { grep -E "$1" /tmp/.ks_sdr | awk -F'|' '{print $5}' | grep -oE '[0-9]+' | sort -n | tail -1; }
  INLET=$(t 'Inlet Ambient'); CPU=$(t 'CPU 1( PkgTmp)? '); PCIZ=$(t 'PCI [0-9] Zone'); PSUT=$(t 'P/S 1 ')
}
gpu() {    # sets GT (C) and GAGE (s since last reading); guest telemetry while the VM lives, host hwmon after
  GT=; GAGE=0
  if vm_alive && [ -s "$GUEST_TEL" ]; then
    GT=$(grep -aoE 'GPU [0-9]+' "$GUEST_TEL" | tail -1 | awk '{print $2}'); GAGE=$(( $(date +%s) - $(stat -c %Y "$GUEST_TEL") ))
  elif [ -n "$BDF" ]; then
    for h in /sys/bus/pci/devices/$BDF/hwmon/hwmon*/temp1_input; do [ -r "$h" ] && GT=$(( $(cat "$h") / 1000 )); done
  fi
}
vm_alive() { [ -s "$VMPID_FILE" ] && kill -0 "$(cat "$VMPID_FILE")" 2>/dev/null; }
hot() {    # prints the reason if anything is over, else nothing
  r=""
  [ -n "$W" ] && [ "$W" -gt "$WATTS_MAX" ] && r="$r watts=$W>$WATTS_MAX"
  [ -n "$PCIZ" ] && [ "$PCIZ" -gt "$PCIZONE_MAX" ] && r="$r pcizone=$PCIZ>$PCIZONE_MAX"
  [ -n "$CPU" ] && [ "$CPU" -gt "$CPU_MAX" ] && r="$r cpu=$CPU>$CPU_MAX"
  [ -n "$INLET" ] && [ "$INLET" -gt "$INLET_MAX" ] && r="$r inlet=$INLET>$INLET_MAX"
  [ -n "$PSUT" ] && [ "$PSUT" -gt "$PSU_TEMP_MAX" ] && r="$r psu=$PSUT>$PSU_TEMP_MAX"
  [ -n "$GT" ] && [ "$GT" -gt "$GPU_MAX" ] && r="$r gpu=$GT>$GPU_MAX"
  vm_alive && [ "$GAGE" -gt "$GPU_STALE" ] && r="$r gpu_telemetry_stale=${GAGE}s"
  echo "$r"
}
stage=0; since=0; n=0
log "killswitch up: BDF=${BDF:-none} vm=$VMPID_FILE dry=$DRY limits gpu=$GPU_MAX pcizone=$PCIZONE_MAX cpu=$CPU_MAX inlet=$INLET_MAX psu=$PSU_TEMP_MAX watts=$WATTS_MAX"
while :; do
  sens; gpu; R=$(hot); now=$(date +%s); n=$((n+1))
  [ $((n % 5)) = 1 ] && log "ok? W=$W inlet=$INLET cpu=$CPU pcizone=$PCIZ psu=$PSUT gpu=${GT:--} (age ${GAGE}s) vm=$(vm_alive && echo up || echo down) stage=$stage"
  if [ -n "$R" ]; then
    if [ $stage = 0 ] || [ $((now - since)) -ge "$COOL_WAIT" ]; then
      stage=$((stage+1)); since=$now; log "TRIP stage $stage:$R"
      case $stage in
        1) if vm_alive; then act "kill -9 $(cat "$VMPID_FILE")"; else stage=2; fi ;;
      esac
      if [ $stage = 2 ]; then
        [ -n "$KILL_PATTERN" ] && act "pkill -9 -f '$KILL_PATTERN'"
        [ -n "$BDF" ] && act "echo bus > /sys/bus/pci/devices/$BDF/reset_method; echo 1 > /sys/bus/pci/devices/$BDF/reset"
      fi
      [ $stage -ge 3 ] && { act "ipmitool chassis power soft"; log "stage 3 sent, exiting"; exit 3; }
    fi
  elif [ $stage -gt 0 ] && [ $((now - since)) -ge "$COOL_WAIT" ]; then
    log "cooled: back under all limits at stage $stage"; stage=0
  fi
  sleep "$EVERY"
done
