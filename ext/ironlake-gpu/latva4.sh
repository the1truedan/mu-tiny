#!/bin/sh
# Zero-frame dig (Dan 12/11), layer by layer on Ironlake: decode paths that also run EU kernels through the media pipeline.
echo 1 > /sys/class/drm/card0/error 2>/dev/null
timeout 500 docker run --rm --device /dev/dri alpine:edge sh -c '
apk add -q ffmpeg libva-intel-driver >/dev/null 2>&1; export LIBVA_DRIVER_NAME=i965; cd /tmp
ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=s=320x240:r=25 -frames:v 25 -c:v mpeg2video -q:v 3 m2.mpg
ffmpeg -hide_banner -loglevel error -f lavfi -i testsrc2=s=320x240:r=25 -frames:v 25 -c:v libx264 -profile:v main -pix_fmt yuv420p h264.mp4 2>/dev/null || echo NO_X264
st() { ffmpeg -hide_banner -nostats -f rawvideo -pix_fmt nv12 -s 320x240 -i $1 -f rawvideo -pix_fmt nv12 -s 320x240 -i $2 -lavfi "[0][1]ssim" -f null - 2>&1 | grep -oE "All:[0-9.]+"; }
mn() { od -An -tu1 -v $1 | tr -s " " "\n" | awk "NF{s+=\$1;n++} END{printf \"mean %.1f\", s/n}"; }
for c in m2.mpg h264.mp4; do [ -f $c ] || continue
  ffmpeg -hide_banner -loglevel error -i $c -pix_fmt nv12 -f rawvideo cpu_$c.yuv
  ffmpeg -hide_banner -loglevel warning -hwaccel vaapi -hwaccel_device /dev/dri/renderD128 -hwaccel_output_format vaapi -i $c -vf hwdownload,format=nv12 -f rawvideo gpu_$c.yuv 2>&1 | grep -v "^$" | head -3
  echo "DECODE $c: cpu $(mn cpu_$c.yuv) gpu $(mn gpu_$c.yuv) ssim $(st gpu_$c.yuv cpu_$c.yuv)"
done
# the failing path again, with ffmpeg verbose on the VPP setup
ffmpeg -hide_banner -loglevel verbose -vaapi_device /dev/dri/renderD128 -f lavfi -i testsrc2=s=640x480 -frames:v 1 -vf "format=nv12,hwupload,scale_vaapi=w=320:h=240:format=nv12,hwdownload,format=nv12" -f rawvideo g.yuv 2>&1 | grep -iE "vaapi|pipeline|filter|surface|format|error" | head -12 | cut -c1-140
# same-size VPP (no scaling) and a CSC-only path
ffmpeg -hide_banner -loglevel error -vaapi_device /dev/dri/renderD128 -f lavfi -i testsrc2=s=320x240 -frames:v 1 -vf "format=nv12,hwupload,scale_vaapi=w=320:h=240:format=nv12,hwdownload,format=nv12" -f rawvideo same.yuv; echo "VPP same-size nv12: $(mn same.yuv)"
ffmpeg -hide_banner -loglevel error -vaapi_device /dev/dri/renderD128 -f lavfi -i testsrc2=s=320x240 -frames:v 1 -vf "format=yuv420p,hwupload,scale_vaapi=format=nv12,hwdownload,format=nv12" -f rawvideo csc.yuv 2>&1 | head -2; echo "VPP i420->nv12: $( [ -s csc.yuv ] && mn csc.yuv || echo none)"'
echo "## error state: $(head -c 300 /sys/class/drm/card0/error 2>/dev/null | head -3 | tr "\n" " ")"
dmesg | tail -5 | cut -c1-130
