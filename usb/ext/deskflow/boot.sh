#!/bin/sh
# ext/deskflow/boot.sh (Dan 12/03): M4RV's keyboard + mouse on this µ node, loaded at boot by /etc/local.d/mu-ext.start (before the DEK menu).
# Deskflow 1.26 client (Alpine edge/testing) types into an invisible X screen (Xvfb :7); mu_kvm_bridge.py copies those keys and moves onto a
# /dev/uinput keyboard + mouse, so the FSR player and the DEK menu read them like a real keyboard. The player keeps raw KMS: speed tests unchanged.
# Off: rm ext/deskflow/boot.sh (or MU_KVM=0 in /etc/conf.d/local). Server: M4RV 192.168.1.100:24800 (MU_KVM_SERVER to change).
[ "${MU_KVM:-1}" = 0 ] && exit 0
H=$(cd "$(dirname "$0")" && pwd); S=${MU_KVM_SERVER:-192.168.1.100}; N=$(hostname | cut -d. -f1 | tr A-Z a-z)
case "$N" in *acer*|*cb*) N=acer ;; *asus*|*kepler*) N=asus ;; esac; [ -n "${MU_KVM_NAME:-}" ] && N=$MU_KVM_NAME
U=$(getent passwd 1000 | cut -d: -f1); U=${U:-dtm}; L=/tmp/mu-kvm; mkdir -p $L; chown "$U" $L; chmod 755 $L
modprobe uinput 2>/dev/null; [ -e /dev/uinput ] || { echo "no /dev/uinput" > $L/boot.log; exit 0; }
# small pieces first, so the virtual keyboard exists before the player starts and grabs keyboards
need=; for p in py3-evdev py3-xlib xvfb; do apk info -e $p >/dev/null 2>&1 || need="$need $p"; done
[ -n "$need" ] && timeout 90 apk add -q $need >> $L/boot.log 2>&1
(setsid python3 -I "$H/mu_kvm_bridge.py" :7 > $L/bridge.log 2>&1 < /dev/null &)
i=0; while [ $i -lt 20 ] && ! grep -q "mu-kvm deskflow" /proc/bus/input/devices; do sleep 0.2; i=$((i+1)); done
# the rest in the background: Deskflow (+ Qt) from edge/testing, Xvfb at the panel size, the client
(
grep -q "^@edgetesting " /etc/apk/repositories || echo "@edgetesting https://dl-cdn.alpinelinux.org/alpine/edge/testing" >> /etc/apk/repositories
command -v deskflow-core >/dev/null || timeout 300 apk add -q deskflow@edgetesting
IFS=, read -r W Hh < /sys/class/graphics/fb0/virtual_size 2>/dev/null; W=${W:-1366}; Hh=${Hh:-768}
pidof Xvfb >/dev/null || su "$U" -s /bin/sh -c "setsid Xvfb :7 -screen 0 ${W}x${Hh}x24 -nolisten tcp +extension RECORD +extension XTEST > $L/xvfb.log 2>&1 < /dev/null &"
C=$(getent passwd "$U" | cut -d: -f6)/.config/Deskflow; mkdir -p "$C"
printf '[core]\ncoreMode=1\ncomputerName=%s\nscreenName=%s\nport=24800\n[client]\nremoteHost=%s\n[security]\ntlsEnabled=false\ncheckPeerFingerprints=false\n[log]\nlevel=INFO\n' "$N" "$N" "$S" > "$C/Deskflow.conf"
chown -R "$U" "$(dirname "$C")"; sleep 2
su "$U" -s /bin/sh -c "DISPLAY=:7 setsid deskflow-core client -s $C/Deskflow.conf > $L/client.log 2>&1 < /dev/null &"
) >> $L/boot.log 2>&1 &
exit 0
