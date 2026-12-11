#!/bin/sh
timeout 400 docker run --rm --device /dev/dri -v /tmp/ivdb:/b alpine:edge sh -c '
apk add -q ffmpeg libva-intel-driver strace >/dev/null 2>&1 || exit 3
export LIBVA_DRIVERS_PATH=/b/drv LIBVA_DRIVER_NAME=i965; cd /tmp
V="-hide_banner -loglevel error -vaapi_device /dev/dri/renderD128 -f lavfi -i testsrc2=s=320x240 -frames:v 1"
for t in "scale_vaapi=w=160:h=120" ; do
strace -f -e trace=ioctl -e signal=none -o st.txt ffmpeg $V -vf "format=nv12,hwupload,$t,hwdownload,format=nv12" -f rawvideo o.yuv 2>/dev/null
echo "== VPP $t"; grep -E "EXECBUFFER" st.txt | sed -E "s/^[0-9]+ +//; s/\{.*\}/{..}/" | sort | uniq -c | head -8
grep -E "= -1 E" st.txt | sed -E "s/^[0-9]+ +//" | cut -c1-120 | sort | uniq -c | head -8; done
ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=s=320x240:r=25 -frames:v 5 -c:v libx264 h.mp4 2>/dev/null
strace -f -e trace=ioctl -e signal=none -o st2.txt ffmpeg -hide_banner -loglevel error -hwaccel vaapi -hwaccel_device /dev/dri/renderD128 -i h.mp4 -f null - 2>/dev/null
echo "== H264 decode (works)"; grep -E "EXECBUFFER" st2.txt | sed -E "s/^[0-9]+ +//; s/\{.*\}/{..}/" | sort | uniq -c | head -6; grep -cE "= -1 E" st2.txt'
