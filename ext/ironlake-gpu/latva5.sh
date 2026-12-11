#!/bin/sh
timeout 400 docker run --rm --device /dev/dri alpine:edge sh -c '
apk add -q ffmpeg libva-intel-driver >/dev/null 2>&1; export LIBVA_DRIVER_NAME=i965; cd /tmp
mn() { [ -s $1 ] || { echo none; return; }; od -An -tu1 -v $1 | tr -s " " "\n" | awk "NF{s+=\$1;n++} END{printf \"mean %.1f\", s/n}"; }
V="-hide_banner -loglevel error -vaapi_device /dev/dri/renderD128 -f lavfi -i testsrc2=s=320x240 -frames:v 1"
ffmpeg $V -vf "format=yuv420p,hwupload,hwdownload,format=yuv420p" -f rawvideo a.yuv; echo "i420 up/down, no kernel: $(mn a.yuv)"
for m in default fast hq nl_anamorphic; do ffmpeg $V -vf "format=nv12,hwupload,scale_vaapi=w=160:h=120:mode=$m,hwdownload,format=nv12" -f rawvideo s_$m.yuv 2>&1 | head -1; echo "scale nv12 320->160 mode=$m: $(mn s_$m.yuv)"; done
ffmpeg $V -vf "format=nv12,hwupload,scale_vaapi=w=640:h=480,hwdownload,format=nv12" -f rawvideo up.yuv; echo "scale nv12 320->640 (up): $(mn up.yuv)"
ffmpeg $V -vf "format=nv12,hwupload,scale_vaapi=w=320:h=240:format=yuv420p,hwdownload,format=yuv420p" -f rawvideo n2p.yuv 2>&1 | head -1; echo "nv12->i420 same size (NV12_PL3 kernel): $(mn n2p.yuv)"
ffmpeg $V -vf "format=nv12,hwupload,procamp_vaapi=b=0,hwdownload,format=nv12" -f rawvideo pa.yuv 2>&1 | head -1; echo "procamp nv12: $(mn pa.yuv)"
ffmpeg $V -vf "format=nv12,hwupload,denoise_vaapi=denoise=10,hwdownload,format=nv12" -f rawvideo dn.yuv 2>&1 | head -1; echo "denoise nv12 (DN kernel): $(mn dn.yuv)"
ffmpeg $V -vf "format=nv12,hwupload,scale_vaapi=w=320:h=240,hwdownload,format=nv12" -f rawvideo same.yuv; echo "nv12 same size: $(mn same.yuv)"'
