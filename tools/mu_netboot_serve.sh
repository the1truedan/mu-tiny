#!/bin/sh
# mu_netboot_serve.sh: netboot µ-tiny from Tower (Dan 12/06 "alpine netboot ... same tiny kernel"). Run on Tower as root.
#   sh mu_netboot_serve.sh <netboot set dir> [minutes=180] [MAC ...]
# The set is build/netboot/ from mu_build_img.sh (vmlinuz-lts, initramfs-lts, modloop-lts, apks/, mu-net.apkovl.tar.gz,
# mudata.tar, boot.ipxe). Two containers, both stop by themselves after <minutes>:
#   mu-nbhttp  busybox httpd on :8098 serving the set (boot.ipxe with @URL@ filled in)
#   mu-pxe     dnsmasq proxy-DHCP + TFTP on br0, answering ONLY the listed MACs (default: the Asus). The router still hands
#              out every address; other PCs on the LAN never see a netboot offer.
# iPXE: pxe/undionly-mu.kpxe (iPXE built with pxe/mu.ipxe embedded: fixed .75 on the Asus, DHCP elsewhere, then
# chain http://192.168.1.2:8098/boot.ipxe).
set -eu
S=$(cd "$1" 2>/dev/null && pwd) || { echo "no netboot set at $1"; exit 1; }; MIN=${2:-180}; if [ $# -ge 2 ]; then shift 2; else shift $#; fi; MACS=${*:-40:16:7e:82:c5:1c}
H=$(cd "$(dirname "$0")" && pwd); P=$H/pxe; URL=http://192.168.1.2:8098; IF=br0
for f in vmlinuz-lts initramfs-lts modloop-lts mu-net.apkovl.tar.gz mudata.tar boot.ipxe; do [ -s "$S/$f" ] || { echo "missing $S/$f"; exit 1; }; done
[ -s "$P/undionly-mu.kpxe" ] || { echo "missing $P/undionly-mu.kpxe"; exit 1; }
(cd "$S" && sha256sum -c SHA256SUMS >/dev/null) || { echo "netboot set fails its SHA256SUMS"; exit 1; }
sed "s|@URL@|$URL|g" "$S/boot.ipxe" > "$S/boot.ipxe.served"
W=$S/.www; rm -rf "$W"; mkdir -p "$W"
for f in vmlinuz-lts initramfs-lts modloop-lts mu-net.apkovl.tar.gz mudata.tar apks; do ln -s "../$f" "$W/$f"; done
cp "$S/boot.ipxe.served" "$W/boot.ipxe"
mkdir -p "$P/tftp"; cp "$P/undionly-mu.kpxe" "$P/tftp/undionly-mu.0"
{ echo "port=0"; echo "log-dhcp"; echo "dhcp-range=192.168.1.0,proxy,255.255.255.0"
  for m in $MACS; do echo "dhcp-host=$m,set:mu"; done
  echo "dhcp-ignore=tag:!mu"; echo "dhcp-match=set:ipxe,175"
  echo 'pxe-prompt="mu-tiny netboot",3'
  echo 'pxe-service=tag:!ipxe,x86PC,"mu-tiny: iPXE",undionly-mu'
  echo "enable-tftp"; echo "tftp-root=/pxe/tftp"; echo "interface=$IF"; echo "bind-interfaces"; } > "$P/dnsmasq.conf"
docker rm -f mu-nbhttp mu-pxe >/dev/null 2>&1 || true
docker run -d --name mu-nbhttp --network host -v "$S:/s:ro" alpine:3.24 \
	sh -c "apk add -q --no-cache busybox-extras && exec timeout $((MIN * 60)) busybox-extras httpd -f -p 8098 -h /s/.www" >/dev/null	# alpine busybox has no httpd
docker run -d --name mu-pxe --network host --cap-add NET_ADMIN --cap-add NET_RAW --cap-add NET_BIND_SERVICE -v "$P:/pxe:ro" \
	alpine:3.24 sh -c "apk add -q --no-cache dnsmasq && exec timeout $((MIN * 60)) dnsmasq -k -C /pxe/dnsmasq.conf --log-facility=-" >/dev/null
sleep 6
for f in boot.ipxe vmlinuz-lts initramfs-lts mu-net.apkovl.tar.gz apks/x86_64/APKINDEX.tar.gz; do
	printf '%s %s\n' "$(curl -s -o /dev/null -w '%{http_code}' "$URL/$f")" "$f"; done
docker logs mu-pxe 2>&1 | tail -2
echo "NETBOOT_SERVING $URL for $MIN min, PXE answers: $MACS"
