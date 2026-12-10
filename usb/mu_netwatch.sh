#!/bin/sh
# µ-tiny network watcher, kit copy (Dan 12/10 "add the hotplug fix"). The image's /etc/local.d/01-mu-netwatch.start runs
# this file when the kit has it, so the watcher updates with a kit push instead of a re-flash. Every 10 s:
# 1. USB devices without a driver get one: Alpine's boot coldplug (hwdrivers) only loads drivers for what is there at boot,
#    so a dock plugged in late, or one that resets after a power cycle, never got its network driver (Asus 12/10: the
#    DisplayLink USB3 dock's network adapter never showed up; the stick has r8152, ax88179, asix, cdc_ncm and cdc_ether)
# 2. wired cards are brought up; a card with a link and no IPv4 gets DHCP; a DHCP client running 60 s with no address
#    (left over from before a USB reset, or stuck) is restarted
# 3. routes through a card with no link are ignored (ignore_routes_with_linkdown), so the live card carries the traffic
#    (Asus 12/10: the dead built-in eth0 kept its fixed .75 and the default route)
# 4. ~90 s and ~5 min after boot: mu-boot.log on MU-TINY, now with USB devices, drivers and this watcher's own log
LOG=/tmp/mu_netwatch.log; T=/run/mu_nw; mkdir -p $T
say() { echo "$(date '+%T') $*" >> $LOG; }
mu_usb() {	# one line per USB device: id, speed, name, drivers bound to its interfaces
	for d in /sys/bus/usb/devices/[0-9]*; do [ -f $d/idVendor ] || continue
		echo "usb ${d##*/} $(cat $d/idVendor):$(cat $d/idProduct) $(cat $d/speed)M $(cat $d/product 2>/dev/null) drv=$(for x in $d/${d##*/}:*/driver; do [ -e $x ] && basename $(readlink $x); done | sort -u | tr '\n' ,)"
	done
}
mu_bootlog() {
	d=$(findfs LABEL=MU-TINY 2>/dev/null) || return 0
	m=$(awk -v d="$d" '$1==d{print $2; exit}' /proc/mounts); t=""
	if [ -n "$m" ]; then mount -o remount,rw "$m" 2>/dev/null || return 0
	else t=/tmp/mu_p1; mkdir -p $t; mount -t vfat -o rw "$d" $t 2>/dev/null || return 0; m=$t; fi
	f=$m/mu-boot.log; [ -f $f ] && [ $(wc -c < $f) -gt 1000000 ] && mv -f $f $f.old
	{ echo "=== $(date '+%F %T') $(hostname) $(cat /sys/class/dmi/id/product_name 2>/dev/null)"; cat /run/mu-ready 2>/dev/null
	  ip -o link | cut -d' ' -f2,9; ip -4 -o addr | awk '{print $2,$4}'; ip route; grep -E 'LABEL=|mudata|^/dev/(sd|nvme|mmc)' /proc/mounts
	  for p in /sys/class/net/*; do [ -e $p/device ] && echo "${p##*/} driver=$(basename $(readlink $p/device/driver) 2>/dev/null) id=$(cat $p/device/vendor $p/device/device 2>/dev/null | tr '\n' ':')$(cat $p/device/../idVendor $p/device/../idProduct 2>/dev/null | tr '\n' ':') carrier=$(cat $p/carrier 2>/dev/null) wifi=$([ -d $p/wireless ] && echo y || echo n)"; done
	  echo "--- USB"; mu_usb
	  echo "--- netwatch"; tail -20 $LOG 2>/dev/null
	  echo "--- PWNED report"; cat /media/mudata/mu/reports/"$(hostname)".txt 2>/dev/null | head -40
	  dmesg | grep -i -E 'eth[0-9]|enp|enx|wlan|link (is )?up|link down|firmware|r8169|r8152|e1000|ax88179|asix|cdc_ncm|cdc_ether|usbnet|usb [0-9-]+: (new|USB disconnect|reset)|MUDATA|EXT4-fs|busy|RO state' | tail -40
	  tail -15 /media/mudata/mu/firstboot.log 2>/dev/null; echo; } >> $f 2>&1
	sync; if [ -n "$t" ]; then umount $t; else mount -o remount,ro "$m" 2>/dev/null; fi
}

for f in /proc/sys/net/ipv4/conf/*/ignore_routes_with_linkdown; do echo 1 > $f; done 2>/dev/null
say "start"
n=0
while :; do
	# 1. driver for any USB interface that has none (each modalias tried once; a display-only interface just stays unbound)
	for d in /sys/bus/usb/devices/*:*; do
		[ -e $d/driver ] && continue; [ -f $d/modalias ] || continue
		a=$(cat $d/modalias); grep -qxF "$a" $T/tried 2>/dev/null && continue
		echo "$a" >> $T/tried
		modprobe -q -b "$a" 2>/dev/null && [ -e $d/driver ] && say "usb ${d##*/}: loaded $(basename $(readlink $d/driver))"
	done
	# 2. wired cards: up, DHCP when linked with no address, restart a DHCP client stuck 60 s
	for p in /sys/class/net/*; do i=${p##*/}
		[ -e $p/device ] || continue; [ -d $p/wireless ] && continue
		echo 1 > /proc/sys/net/ipv4/conf/$i/ignore_routes_with_linkdown 2>/dev/null
		ip link set $i up 2>/dev/null
		[ "$(cat $p/carrier 2>/dev/null)" = 1 ] || { rm -f $T/dhcp.$i; continue; }
		ip -4 -o addr show dev $i | grep -q inet && { rm -f $T/dhcp.$i; continue; }
		now=$(cut -d. -f1 /proc/uptime)
		if pid=$(pgrep -f "udhcpc.*-i $i( |$)"); then
			[ -f $T/dhcp.$i ] || echo $now > $T/dhcp.$i
			[ $((now - $(cat $T/dhcp.$i))) -lt 60 ] && continue
			kill $pid 2>/dev/null; say "$i: DHCP client $pid got no address in 60 s, restarting"
		fi
		udhcpc -b -i $i -x hostname:"$(hostname)" >/dev/null 2>&1; echo $now > $T/dhcp.$i; say "$i: link up, no address, DHCP started"
	done
	n=$((n+1)); case $n in 9|30) mu_bootlog ;; esac	# ~90 s and ~5 min: offline PCs leave their result on the stick (Dan 12/06)
	sleep 10
done
