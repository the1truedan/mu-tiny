#!/bin/sh
rm -rf /tmp/ivdb/ivd && tar -C /tmp/ivdb -xzf /tmp/ivd_dbg.tgz
timeout 1500 docker run --rm --device /dev/dri -v /tmp/ivdb:/b alpine:edge sh -c '
apk add -q build-base meson ninja pkgconf libva-dev libdrm-dev ffmpeg python3 >/dev/null 2>&1 || exit 3
cd /b/ivd && meson setup build --buildtype=debugoptimized > /b/meson.log 2>&1 && ninja -C build > /b/ninja.log 2>&1 || { echo BUILD_FAIL; tail -8 /b/ninja.log; exit 4; }
cp build/src/i965_drv_video.so /b/drv/; export LIBVA_DRIVERS_PATH=/b/drv LIBVA_DRIVER_NAME=i965; cd /tmp
mn() { [ -s $1 ] || { echo none; return; }; od -An -tu1 -v $1 | tr -s " " "\n" | awk "NF{s+=\$1;n++} END{printf \"mean %.1f\", s/n}"; }
V="-hide_banner -loglevel error -vaapi_device /dev/dri/renderD128 -f lavfi -i testsrc2=s=320x240 -frames:v 1"
for f in 1 5 6; do for w in 320 160; do h=$((w*3/4))
  MUFORCE=$f ffmpeg $V -vf "format=nv12,hwupload,scale_vaapi=w=$w:h=$h,hwdownload,format=nv12" -f rawvideo o.yuv 2>e.txt
  echo "force pp $f, 320->$w: $(mn o.yuv) $(grep -c "MUDBG force" e.txt) dispatches"; rm -f o.yuv; done; done'
dmesg | grep -iE "i915" | tail -2 | cut -c1-120
