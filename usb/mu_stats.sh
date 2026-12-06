#!/bin/sh
# mu_stats.sh: fleet stats at boot (Dan 12/03 "add it to the stick setup"). node-exporter on :9100 for Tower's Prometheus,
# which feeds Grafana "Fleet heads-up" and the P.H.O.N.E.M.E.S. stats squares. Adds package watts (RAPL): the kernel keeps
# energy_uj root-only (a timing side channel guard), so this opens just those counters to the exporter's own user.
# Runs from mu_max.sh (every boot, sticks already out) and mu_node_setup.sh (new sticks). Safe to run again.
ip route 2>/dev/null | grep -q '^default' || NONET=--no-network	# offline: never wait on the mirrors (12/06)
command -v node_exporter >/dev/null 2>&1 || apk add -q ${NONET:-} prometheus-node-exporter prometheus-node-exporter-openrc 2>/dev/null || exit 0
printf 'ARGS="--collector.rapl --collector.thermal_zone --collector.hwmon --collector.powersupplyclass"\n' > /etc/conf.d/node-exporter
chmod a+r /sys/class/powercap/intel-rapl:*/energy_uj /sys/class/powercap/intel-rapl:*:*/energy_uj 2>/dev/null
rc-update add node-exporter default >/dev/null 2>&1
rc-service node-exporter restart >/dev/null 2>&1 || rc-service node-exporter start >/dev/null 2>&1
echo "mu_stats: node-exporter $(rc-service node-exporter status 2>/dev/null | awk '{print $NF}') on :9100, rapl $( [ -r /sys/class/powercap/intel-rapl:0/energy_uj ] && echo readable || echo none)"
