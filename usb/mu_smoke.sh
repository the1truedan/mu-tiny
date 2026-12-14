#!/bin/sh
# mu_smoke.sh: µ's ¬ Q'B'N'R smoketest on one mu node. Prints PASS/FAIL per check and MU_SMOKE <n>/<total>.
# Run as root or with doas, after mu_node_setup.sh:  doas sh /media/usb/mu/mu_smoke.sh
p=0; t=0
ck() { t=$((t+1)); if sh -c "$2" >/dev/null 2>&1; then p=$((p+1)); echo "PASS $1"; else echo "FAIL $1"; fi; }

echo "name $(hostname)  kernel $(uname -r)  alpine $(cat /etc/alpine-release)"
ck "hostname is RAM-VENDOR-CPU-GPU-DISK-mac6" 'hostname | grep -Eq "^[0-9]+[MG]-[A-Z0-9]+-[A-Z0-9-]+-[A-Z]+-([0-9.]+[GT]|NOHDD)-[0-9a-f]{6}$"'
ck "DHCP address"                 'ip -4 -o addr show scope global | grep -v -E " (docker|br-|veth|virbr)" | grep -q inet'
ck "default route + DNS"          'ip route | grep -q default && nslookup dl-cdn.alpinelinux.org'
ck "clock synced (chrony)"        '{ chronyc tracking 2>/dev/null || doas -n chronyc tracking; } | grep -q "Leap status *: Normal"'	# non-root cannot open /run/chrony (12/14 Dell false FAIL)
ck "sshd running, keys only"      'rc-service sshd status && grep -q "^PasswordAuthentication no" /etc/ssh/sshd_config'
ck "doas for wheel"               'test -s /etc/doas.d/00-mu.conf'
ck "docker daemon"                'docker info'
ck "docker runs a container"      'docker run --rm alpine true || docker run --rm mu-tiny true'
ck "mu-tiny image present"     'docker image inspect mu-tiny'

# tinygrad: GPU path needs Ampere+ with the NVIDIA open module; old boxes run the CPU path
if [ -e /dev/nvidia0 ]; then
	ck "tinygrad NV matmul" 'docker run --rm --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm mu-tiny python /opt/tg/tg_test.py | grep -q "ok=True"'
else
	ck "tinygrad CPU matmul" 'docker run --rm -e DEV=CPU:TCC mu-tiny python /opt/tg/tg_test.py | grep -q "ok=True"'
fi
ck "swarm-ready (not yet in one)" 'docker info --format "{{.Swarm.LocalNodeState}}" | grep -Eq "inactive|active"'

echo "RAM $(free -m | awk '/Mem:/{print $2" MB, "$7" MB free"}')  docker root $(docker info --format '{{.DockerRootDir}}' 2>/dev/null) on $(df -h /var/lib/docker | awk 'NR==2{print $1", "$4" free"}')"
echo "MU_SMOKE $p/$t $(hostname)"
