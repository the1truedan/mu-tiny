#!/bin/sh
# mu_xnine.sh: a minimal X session for Wine + Gallium Nine on old Intel graphics (Dan 12/09: E6410 Ironlake, crocus, no Vulkan);
# on AMD/NVIDIA the modesetting driver + glamor, Wine + DXVK on RADV/NVK (12/10). Wine games without X: ext/cdr (Xvfb in a box).
# Everything lives in its own Alpine root on the stick's ext4 data partition (<kit>/xnine), run through chroot: it survives
# reboots, keeps the ~480 MB RAM root free, and never touches the stick's own packages. Mesa 25.1 + Nine (built on Tower,
# Nine left Mesa after 25.1) goes in <kit>/xnine/opt/mesa-nine. Needs root.
#   sh mu_xnine.sh install   apk the X server, intel DDX (DRI3, no glamor needed on Gen5), twm, xterm, glxinfo, wine into the root
#   sh mu_xnine.sh start     stop the text menu + key listener, X on vt7 with twm and an xterm, print the GL renderer and DRI3
#   sh mu_xnine.sh stop      X down, back to tty1 and the menu (mu_dek.sh picks DEK or text by Vulkan), key listener back
#   sh mu_xnine.sh status
# Input: the stick runs mdev (no udev), so X cannot hotplug. The config lists every keyboard (kbd + leds) and every mouse or
# touchpad from /proc/bus/input/devices at start time, so it follows whatever PC the stick is in.
M=$(cd "$(dirname "$0")" && pwd); R=$M/xnine; D=:0
# AMD and NVIDIA (Inspiron 5555 Radeon R5, 12/10): the modesetting DDX with glamor (needs EGL + GBM), RADV/NVK for DXVK
VEN=$(cat /sys/class/drm/renderD128/device/vendor 2>/dev/null); case $VEN in 0x8086) DDX=intel ;; *) DDX=modesetting ;; esac
PKGS="alpine-baselayout busybox xorg-server xf86-video-intel xf86-input-libinput xinit xrandr xdpyinfo xterm twm mesa-utils mesa-dri-gallium mesa-gl mesa-egl mesa-gbm mesa-vulkan-ati vulkan-loader font-misc-misc font-cursor-misc wine"
binds() { for d in dev proc sys tmp; do mkdir -p "$R/$d"; mountpoint -q "$R/$d" || mount --bind "/$d" "$R/$d"; done; mountpoint -q "$R/dev/pts" || mount --bind /dev/pts "$R/dev/pts"; }
unbinds() { for d in dev/pts dev proc sys tmp; do mountpoint -q "$R/$d" && umount "$R/$d"; done; return 0; }
xpid() { pgrep -f "^Xorg $D " | head -1; }
conf() {
	f=$R/etc/X11/xorg.conf.d/10-mu.conf; mkdir -p "${f%/*}"
	{ printf 'Section "ServerFlags"\n  Option "AutoAddDevices" "false"\n  Option "AutoEnableDevices" "false"\nEndSection\n'
	  if [ "$DDX" = intel ]; then printf 'Section "Device"\n  Identifier "gpu"\n  Driver "intel"\n  Option "AccelMethod" "sna"\n  Option "DRI" "3"\nEndSection\n'
	  else printf 'Section "Device"\n  Identifier "gpu"\n  Driver "modesetting"\n  Option "AccelMethod" "glamor"\n  Option "DRI" "3"\nEndSection\n'; fi
	  awk -v RS= '/H: Handlers=.*(kbd.*leds|leds.*kbd)/ || /H: Handlers=.*mouse/ {
		n=""; e=""; k = ($0 ~ /Handlers=.*mouse/) ? "pointer" : "keyboard"
		if (match($0, /N: Name="[^"]*"/)) n = substr($0, RSTART+9, RLENGTH-10)
		if (match($0, /event[0-9]+/)) e = substr($0, RSTART, RLENGTH)
		if (e != "") printf "Section \"InputDevice\"\n  Identifier \"%s %s\"\n  Driver \"libinput\"\n  Option \"Device\" \"/dev/input/%s\"\n  Option \"Core%s\" \"true\"\nEndSection\n", k, e, e, (k == "pointer" ? "Pointer" : "Keyboard") }' /proc/bus/input/devices
	  printf 'Section "ServerLayout"\n  Identifier "mu"\n'
	  awk -v RS= '/H: Handlers=.*(kbd.*leds|leds.*kbd)/ || /H: Handlers=.*mouse/ { k = ($0 ~ /Handlers=.*mouse/) ? "pointer" : "keyboard"
		if (match($0, /event[0-9]+/)) printf "  InputDevice \"%s %s\"\n", k, substr($0, RSTART, RLENGTH) }' /proc/bus/input/devices
	  printf 'EndSection\n'; } > "$f"
	grep -c InputDevice "$f" | sed 's/^/input lines: /'
}
case ${1:-status} in
install)
	mkdir -p "$R"
	apk --root "$R" --initdb --keys-dir /etc/apk/keys --repositories-file /etc/apk/repositories --arch x86_64 --no-progress add $PKGS 2>&1 | grep -vE "^WARNING: opening /media/sdb1" | tail -3
	du -sh "$R" | cut -f1 | sed 's/^/xnine root: /' ;;
start)
	[ -d "$R/usr/bin" ] || { echo "not installed: sh $0 install"; exit 1; }
	[ -n "$(xpid)" ] && { echo "X already up on $D"; exit 0; }
	for p in $(pgrep -f "[m]u_menu.py|[m]u_keyd.py|[m]u_dek.sh|[f]srvk"); do kill "$p" 2>/dev/null; done
	conf; binds
	chroot "$R" /bin/sh -c "Xorg $D vt7 -nolisten tcp -noreset -logfile /tmp/mu_xnine.log >/dev/null 2>&1 &"
	i=0; until [ -S /tmp/.X11-unix/X${D#:} ]; do sleep .3; i=$((i+1)); [ $i -ge 60 ] && { echo "X did not start:"; grep -E "\(EE\)" /tmp/mu_xnine.log | head -8; exit 1; }; done
	chroot "$R" /bin/sh -c "export DISPLAY=$D HOME=/root; twm >/dev/null 2>&1 & xterm -geometry 100x30+20+20 >/dev/null 2>&1 &"
	sleep 2; echo "X up on $D (vt7)"
	chroot "$R" /bin/sh -c "export DISPLAY=$D; glxinfo -B 2>&1 | grep -E 'renderer string|OpenGL version|direct rendering'; xdpyinfo | grep -oE 'DRI3|DRI2|GLX' | sort -u | tr '\n' ' '; echo"
	grep -E "(intel|modeset)\(0\): (SNA|glamor|DRI3|direct rendering|Using)|\(EE\)" /tmp/mu_xnine.log | head -6 | cut -c1-140 ;;
stop)
	p=$(xpid); [ -n "$p" ] && kill "$p"; sleep 2; unbinds; chvt 1 2>/dev/null
	(setsid sh "$M/mu_dek.sh" >/dev/null 2>&1 </dev/null &); (setsid python3 "$M/mu_keyd.py" >/dev/null 2>&1 </dev/null &)
	echo "X down, menu back on tty1" ;;
status)
	[ -d "$R/usr/bin" ] && du -sh "$R" | cut -f1 | sed 's/^/installed, /' || echo "not installed"
	p=$(xpid); [ -n "$p" ] && echo "X up on $D, pid $p" || echo "X not running" ;;
*) echo "usage: sh $0 install|start|stop|status"; exit 2 ;;
esac
