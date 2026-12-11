#!/bin/sh
# mu_video_test.sh: could this node be a Tdarr transcode node? (Dan 12/10, E6410). Makes its own 20 s 1080p30 H.264 source
# (test pattern + film grain so the encoder has real work), then times the transcodes a Tdarr flow usually runs:
#   H.264 -> HEVC (libx265 fast, CRF 26)   the common "shrink my library" flow
#   H.264 -> H.264 720p (libx264 veryfast) the "make it play on old devices" flow
#   H.264 -> AV1 (SVT-AV1 preset 10)       newest codec, if this ffmpeg has it
#   GPU decode (VA-API) + CPU HEVC encode  where the iGPU can decode but not encode (Ironlake, Sandy Bridge)
#   VA-API encode H.264 / HEVC             only where the GPU has an encoder
# Speed is fps and x real time; plus how long a 2-hour 1080p movie would take. Usage: doas sh mu_video_test.sh
set -u
HERE=$(cd "$(dirname "$0")" && pwd); H=$(hostname); R=$HERE/reports/$H.video.txt; mkdir -p "$HERE/reports"; W=/tmp/mu_video; mkdir -p $W
# VA driver for the GPU this PC has, even when ffmpeg is already there (AMD Inspiron 12/10 had ffmpeg but no radeonsi VA driver):
# Intel = i965 (Gen4-9) + iHD (Gen8+: Broadwell and newer, HEVC 10-bit encode on Kaby Lake HD 630); AMD/NVIDIA = Mesa gallium
case $(cat /sys/class/drm/renderD128/device/vendor 2>/dev/null) in 0x8086) VAD="libva-intel-driver intel-media-driver" ;; *) VAD=mesa-va-gallium ;; esac
[ "$(id -u)" = 0 ] && { command -v ffmpeg >/dev/null && apk info -e $VAD >/dev/null 2>&1; } || { [ "$(id -u)" = 0 ] && apk add -q ffmpeg $VAD libva-utils >/dev/null 2>&1; }
command -v ffmpeg >/dev/null || { echo "VIDEO no ffmpeg (offline and not on the stick)" | tee "$R"; exit 1; }
echo "== $H $(date '+%F %T') threads=$(nproc) cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ *//')" | tee "$R"
S=$W/src_1080p.mp4; F=600   # 20 s at 30 fps
[ -s $S ] || ffmpeg -v error -y -f lavfi -i testsrc2=s=1920x1080:r=30 -t 20 -vf noise=alls=10:allf=t -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p $S
N=$(ls /dev/dri/renderD* 2>/dev/null | head -1)
t() {	# t NAME ffmpeg-args... : time one transcode to /dev/null
	n=$1; shift; a=$(date +%s.%N)
	if timeout 900 ffmpeg -v error -y "$@" -f null - 2>$W/err.txt; then
		b=$(date +%s.%N); awk -v n="$n" -v a=$a -v b=$b -v f=$F 'BEGIN { s = b - a; fps = f / s; printf "VIDEO %-34s %6.1f fps = %5.2fx real time; a 2 h 1080p30 movie takes %.1f h\n", n, fps, fps / 30, 2 * 30 / fps }' | tee -a "$R"
	else echo "VIDEO $n: not available here ($(head -c 120 $W/err.txt | tr '\n' ' '))" | tee -a "$R"; fi; }
t "h264->hevc x265 fast crf26"   -i $S -c:v libx265 -preset fast -crf 26 -x265-params log-level=error
t "h264->h264 720p x264 veryfast" -i $S -vf scale=1280:720 -c:v libx264 -preset veryfast -crf 22
t "h264->av1 svt-av1 preset 10"  -i $S -c:v libsvtav1 -preset 10 -crf 35
if [ -n "$N" ]; then
	t "vaapi decode + x265 fast"   -hwaccel vaapi -hwaccel_device $N -i $S -c:v libx265 -preset fast -crf 26 -x265-params log-level=error
	t "vaapi encode h264"          -vaapi_device $N -i $S -vf format=nv12,hwupload -c:v h264_vaapi -qp 24
	t "vaapi encode hevc"          -vaapi_device $N -i $S -vf format=nv12,hwupload -c:v hevc_vaapi -qp 26
fi
echo "PLAY|VIDEO HEVC $(grep -m1 'x265 fast crf26' "$R" | grep -o '[0-9.]* fps' | head -1)"
echo "report: $R"
