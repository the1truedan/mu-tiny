#!/bin/sh
# Capture + decode Gen5 batches: VPP scale (writes nothing) vs H.264 decode (works) (Dan 12/11 batch diff)
mkdir -p /tmp/cap && cp /tmp/mt/aubinator /tmp/mt/libintel_dump_gpu.so /tmp/cap/
timeout 600 docker run --rm --device /dev/dri -v /tmp/cap:/c alpine:edge sh -c '
apk add -q ffmpeg libva-intel-driver expat zlib zstd-libs libelf >/dev/null 2>&1 || exit 3
export LIBVA_DRIVER_NAME=i965; cd /c
ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=s=320x240:r=25 -frames:v 1 -c:v libx264 h.mp4 2>/dev/null
cap() { n=$1; shift; printf "file=/c/$n.aub\n" > cfg_$n; LD_PRELOAD=/c/libintel_dump_gpu.so INTEL_DUMP_GPU_CONFIG=/c/cfg_$n "$@" 2> err_$n.txt; echo "$n rc=$? aub $(wc -c < $n.aub 2>/dev/null) bytes; $(grep -v "^$" err_$n.txt | head -2 | tr "\n" " " | cut -c1-150)"; }
cap vpp ffmpeg -hide_banner -loglevel error -vaapi_device /dev/dri/renderD128 -f lavfi -i testsrc2=s=320x240 -frames:v 1 -vf "format=nv12,hwupload,scale_vaapi=w=160:h=120,hwdownload,format=nv12" -f rawvideo o.yuv
cap h264 ffmpeg -hide_banner -loglevel error -hwaccel vaapi -hwaccel_device /dev/dri/renderD128 -i h.mp4 -f null -
for n in vpp h264; do [ -s $n.aub ] && ./aubinator --no-pager --color=never $n.aub > $n.txt 2> $n.dec_err; echo "$n decoded $(wc -l < $n.txt) lines, err: $(head -c 150 $n.dec_err)"; done
for n in vpp h264; do echo "== $n commands"; grep -oE "^0x[0-9a-f]+: +0x[0-9a-f]+: +[A-Z_0-9]+" $n.txt | awk "{print \$3}" | uniq -c | head -40; done'
