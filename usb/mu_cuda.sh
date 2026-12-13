#!/bin/sh
# mu_cuda.sh: the lowest-profile NVIDIA CUDA path on a µ node, pulled on the box, never bundled (Dan 12/12, "go kepler",
# "mu-tiny docker ... lowest profile cuda driver + lowest profile driver free ... dont bundle, but have it pull").
# The driver-free profile stays as it is: nouveau/NVK (Mesa) for every NVIDIA card, mu_nvrs.sh (nvdriver's nvidia_rs) for Maxwell-Volta.
# This one is the vendor profile: NVIDIA's kernel module built here against this kernel, plus only the user-space
# libraries CUDA needs, run from a glibc container (the host is musl). Proven 12/12 on the Asus GT 745M (Kepler sm_30):
# tinygrad 2048 matmul 49.4 GFLOPS, 114 with BEAM=2 (nouveau: 28.7). Notes: grokcode prototypes/nvdriver_lab/kepler470/.
# Usage: mu_cuda.sh [status|pull|build|load|unload|tg [ENV=..]|auto]
#   status  cards, branch picked, store, cached pieces, who drives the card, boot line
#   pull    NVIDIA-Linux-x86_64-<ver>.run from the lab mirror (else NVIDIA), SHA-512 checked, extracted into the store;
#           kept pieces only: kernel sources, libcuda + ptxjit + nvml + nvidia-smi (+ GSP firmware on Turing+). The .run is deleted.
#   build   the kernel modules in alpine:<this release> with the exact linux-lts-dev of the running kernel (470: AUR
#           nvidia-470xx-utils patch set, fetched now); cached per kernel + driver in <store>/ko/<uname -r>/<ver>/
#   load    insmod nvidia + nvidia-uvm, make /dev/nvidia* . Refuses if nouveau started the card this boot: on Kepler that
#           ends in Xid 62 / RmInitAdapter 0x25:0x65 (seen 12/12). Boot once with modprobe.blacklist=nouveau instead.
#   unload  remove nodes + modules (nouveau comes back on the next boot)
#   tg      tinygrad matmul check in python:3.12-slim (pulled), libraries mounted from the store; extra args = env (BEAM=2).
#           No LLVM: tinygrad's CPU-side queue code compiles with a 0.4 MB libtcc.so built once into <store>/tcc (TCC_PATH).
#           Kit on the Asus 12/12: modules 44 MB stripped, libs 35, python:3.12-slim 169, numpy 66, tinygrad 45, BEAM cache 26 = ~385 MB.
#   auto    boot hook: only when the kernel line has mu.cuda=1: pull, build, load. Log <kit>/reports/cuda.log
# Store: $MU_CUDA_STORE, else the first of /media/mustore, /media/mu-user, /tmp (RAM) with room (2 GB; RAM needs 3 GB free).
# Branch: Kepler (GK10x/GK11x/GK20x) -> 470.256.02, Maxwell and newer -> 580.178.04. Fermi and older: no CUDA profile.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
MIRROR=${MU_CUDA_URL-http://192.168.1.2:8099/nvidia}
say() { echo "cuda: $*"; }
drv() { basename "$(readlink "/sys/bus/pci/devices/$1/driver" 2>/dev/null)" 2>/dev/null || echo none; }

card() {	# first NVIDIA display device: "bdf id"
	for d in /sys/bus/pci/devices/*; do
		[ "$(cat "$d/vendor")" = 0x10de ] || continue
		case $(cat "$d/class") in 0x03*) ;; *) continue ;; esac
		echo "$(basename "$d") $(cat "$d/device")"; return
	done
}
branch() {	# PCI device id -> driver version, or nothing
	i=$(( $1 ))
	if   [ $i -ge $((0x0fc0)) ] && [ $i -lt $((0x1040)) ]; then echo 470.256.02	# GK107, GK110
	elif [ $i -ge $((0x1180)) ] && [ $i -lt $((0x1200)) ]; then echo 470.256.02	# GK104, GK106
	elif [ $i -ge $((0x1280)) ] && [ $i -lt $((0x1300)) ]; then echo 470.256.02	# GK208
	elif [ $i -ge $((0x1340)) ]; then echo 580.178.04				# GM108 and newer
	fi
}
sha() { case $1 in
	470.256.02) echo a837946dd24d7945c1962a695f1f31965f3ceb6927f52cd08fd51b8db138b7a888bbeab69243f5c8468a7bd7ccd47f5dbdb48a1ca81264866c1ebb7d88628f88 ;;
	*) echo "" ;; esac; }	# 580: no pinned hash yet; the mirror copy is trusted, NVIDIA's is checked with its own .run self-check
store() {
	[ -n "${MU_CUDA_STORE:-}" ] && { echo "$MU_CUDA_STORE"; return; }
	for m in /media/mustore /media/mu-user; do
		mountpoint -q "$m" || continue
		[ "$(df -Pm "$m" | awk 'NR==2{print $4}')" -ge 2048 ] && { echo "$m/mu-cuda"; return; }
	done
	[ "$(awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo)" -ge 3072 ] && { echo /tmp/mu-cuda; return; }
	echo ""
}

set -- "${1:-status}" "$(shift 2>/dev/null; echo "$@")"
C=$(card); B=${C%% *}; ID=${C#* }; VER=$( [ -n "$C" ] && branch "$ID"); S=$(store); KV=$(uname -r)
P=NVIDIA-Linux-x86_64-$VER; X=$S/$P; KO=$S/ko/$KV/$VER; LIB=$S/lib/$VER

do_status() {
	[ -n "$C" ] || { say "no NVIDIA display device"; return; }
	echo "card: $B id $ID driver=$(drv "$B") boot_vga=$(cat /sys/bus/pci/devices/$B/boot_vga 2>/dev/null)"
	echo "branch: ${VER:-none (Fermi or older: use the driver-free profile)}"
	echo "store: ${S:-none with room}"; echo "pulled: $( [ -s "$LIB/libcuda.so.$VER" ] && echo yes || echo no)  built: $( [ -s "$KO/nvidia.ko" ] && echo "yes ($KO)" || echo no)"
	echo "modules: $(lsmod | awk '/^nvidia/{printf "%s ",$1}')  nodes: $(ls /dev/nvidia* 2>/dev/null | tr '\n' ' ')"
	grep -q 'modprobe.blacklist=nouveau' /proc/cmdline && echo "boot: nouveau blacklisted (card is clean)" || echo "boot: nouveau allowed (add modprobe.blacklist=nouveau to load CUDA)"
}

do_pull() {
	[ -n "$VER" ] && [ -n "$S" ] || { say "no branch or no store"; return 1; }
	[ -s "$LIB/libcuda.so.$VER" ] && [ -d "$X/kernel" ] && { say "already pulled ($S)"; return 0; }
	mkdir -p "$S" "$LIB"; R=$S/$P.run
	L=$(ls /media/*/$P.run /media/*/*/$P.run 2>/dev/null | head -1)	# offline: a .run dropped on MU-USER is used
	if [ -n "$L" ]; then R=$L; say "using $L"
	else
		ok=; for u in ${MIRROR:+$MIRROR/XFree86/Linux-x86_64/$VER/$P.run} https://us.download.nvidia.com/XFree86/Linux-x86_64/$VER/$P.run; do
			say "fetch $u"; wget -q -T 8 -O "$R" "$u" && ok=1 && break; done
		[ -n "$ok" ] || { say "download failed"; return 1; }
	fi
	h=$(sha "$VER"); [ -z "$h" ] || echo "$h  $R" | sha512sum -c - >/dev/null || { say "SHA-512 mismatch on $R"; rm -f "$R"; return 1; }
	rm -rf "$X"; (cd "$S" && sh "$R" --extract-only >/dev/null) || { say "extract failed"; return 1; }
	[ "$R" = "$S/$P.run" ] && rm -f "$R"
	for f in libcuda libnvidia-ptxjitcompiler libnvidia-ml; do cp -f "$X/$f.so.$VER" "$LIB/"; done
	cp -f "$X/nvidia-smi" "$LIB/"
	# keep kernel sources + GSP firmware (Turing+), drop the rest of the 300 MB extraction
	find "$X" -mindepth 1 -maxdepth 1 ! -name kernel ! -name kernel-open ! -name firmware -exec rm -rf {} +
	say "pulled $VER into $S ($(du -sm "$S" | cut -f1) MB)"
}

do_build() {
	[ -s "$KO/nvidia.ko" ] && { say "modules cached ($KO)"; return 0; }
	[ -d "$X/kernel" ] || do_pull || return 1
	REL=$(cut -d. -f1,2 /etc/alpine-release); PKV=$(apk policy linux-lts 2>/dev/null | awk 'NR==2{gsub(/[ :]/,""); print}')
	mkdir -p "$KO"; SRC=kernel; case $VER in 470.*) ;; *) i=$(( ID )); [ $i -ge $((0x1e00)) ] && SRC=kernel-open ;; esac
	say "building $VER ($SRC) for $KV in alpine:$REL, linux-lts-dev=$PKV"
	docker run --rm -v "$S:/s" -e VER="$VER" -e SRC="$SRC" -e PKV="$PKV" -e KO="/s/ko/$KV/$VER" -e P="$P" alpine:"$REL" sh -c '
		set -e; apk add -q build-base bash perl xz curl patch coreutils "linux-lts-dev=$PKV"
		H=$(ls -d /usr/src/linux-headers-*lts | head -1); rm -rf /tmp/b; cp -r "/s/$P/$SRC" /tmp/b; cd /tmp/b
		if [ "${VER%%.*}" = 470 ]; then A=https://aur.archlinux.org/cgit/aur.git/plain
			for p in 0001-Fix-conftest-to-ignore-implicit-function-declaration 0002-Fix-conftest-to-use-a-short-wchar_t \
			  0003-Fix-conftest-to-use-nv_drm_gem_vmap-which-has-the-se kernel-6.10 kernel-6.12 nvidia-470xx-fix-gcc-15 \
			  nvidia-470xx-fix-linux-6.13 nvidia-470xx-fix-linux-6.14 nvidia-470xx-fix-linux-6.15 nvidia-470xx-fix-linux-6.15-followup \
			  nvidia-470xx-fix-linux-6.17 nvidia-470xx-fix-linux-6.19-part1 nvidia-470xx-fix-linux-6.19-part2 nvidia-470xx-fix-linux-7.0 \
			  nvidia-470xx-fix-linux-7.2-part1 nvidia-470xx-fix-linux-7.2-part2 nvidia-470xx-fix-linux-7.2-part3 nvidia-470xx-fix-linux-7.3 \
			  nvidia-470xx-fix-linux-7.4 disable-objtool-override enable-drm-modeset-by-default nvidia-470xx-fix-clang; do
				curl -sfL "$A/$p.patch?h=nvidia-470xx-utils" | patch -p1 -s; done; fi
		make -j"$(nproc)" SYSSRC="$H" modules >/tmp/make.log 2>&1 || { tail -20 /tmp/make.log; exit 1; }
		mkdir -p "$KO"; cp nvidia.ko nvidia-uvm.ko nvidia-modeset.ko "$KO/"; strip --strip-debug "$KO"/*.ko' || { say "build failed"; return 1; }
	say "built: $(ls "$KO" | tr '\n' ' ')($(du -sm "$KO" | cut -f1) MB)"
}

do_tcc() {	# libtcc.so (0.4 MB) for tinygrad's HCQ_RUNTIME_DEV=CPU:TCC, instead of the 152 MB libllvm19 (measured 12/12)
	[ -s "$S/tcc/libtcc.so" ] && return 0
	mkdir -p "$S/tcc"; say "building libtcc.so (tinycc aade7ba, the commit tinygrad pins)"
	docker run --rm -v "$S/tcc:/out" debian:trixie-slim sh -c '
		set -e; apt-get update -qq >/dev/null; apt-get install -y -qq --no-install-recommends gcc make libc6-dev wget ca-certificates >/dev/null 2>&1
		cd /tmp; wget -q -O t.tgz https://github.com/TinyCC/tinycc/archive/aade7bafb59641660bc9a0e21ad0a9a4a1ed346e.tar.gz; tar xzf t.tgz; cd tinycc-*
		./configure --disable-static --prefix=/usr >/dev/null; make -j"$(nproc)" >/dev/null 2>&1; cp libtcc.so libtcc1.a /out/' || { say "libtcc build failed"; return 1; }
}

do_load() {
	[ -n "$VER" ] || { say "no CUDA branch for this card"; return 1; }
	lsmod | grep -q '^nvidia ' && { say "nvidia already loaded"; } || {
		[ "$(drv "$B")" = nouveau ] || grep -q 'nouveau' /proc/modules && ! grep -q 'modprobe.blacklist=nouveau' /proc/cmdline && {
			say "nouveau started $B this boot; NVIDIA cannot take the card over (Xid 62). Boot once with modprobe.blacklist=nouveau."; return 1; }
		[ -s "$KO/nvidia.ko" ] || do_build || return 1
		[ -d "$X/firmware" ] && { mkdir -p /lib/firmware/nvidia/$VER; cp -f "$X"/firmware/*.bin /lib/firmware/nvidia/$VER/ 2>/dev/null; }
		insmod "$KO/nvidia.ko" NVreg_DynamicPowerManagement=0 NVreg_EnableStreamMemOPs=1 || { dmesg | tail -8; return 1; }
		insmod "$KO/nvidia-uvm.ko" || return 1
	}
	U=$(awk '$2=="nvidia-uvm"{print $1}' /proc/devices)
	mk() { [ -c "$1" ] || mknod -m 666 "$1" c "$2" "$3"; }
	mk /dev/nvidiactl 195 255; mk /dev/nvidia0 195 0; mk /dev/nvidia-uvm "$U" 0; mk /dev/nvidia-uvm-tools "$U" 1
	dmesg | grep -E 'NVRM|Xid' | tail -3
}

do_unload() {
	rm -f /dev/nvidiactl /dev/nvidia[0-9]* /dev/nvidia-uvm /dev/nvidia-uvm-tools /dev/nvidia-modeset
	for m in nvidia_drm nvidia_modeset nvidia_uvm nvidia; do lsmod | grep -q "^$m " && rmmod "$m"; done; say "unloaded"
}

do_tg() {	# tinygrad matmul in a pulled python:3.12-slim; the 470 tweaks applied in the container (PTX 7.4, v1 stream memops)
	[ -c /dev/nvidia0 ] || { say "not loaded (mu_cuda.sh load)"; return 1; }
	do_tcc || return 1
	mkdir -p "$S/pip" "$S/tgcache"; L=/tmp/mu-cuda-lib; rm -rf $L; mkdir -p $L; cp "$LIB"/* $L/
	ln -sf libcuda.so.$VER $L/libcuda.so.1; ln -sf libcuda.so.1 $L/libcuda.so; ln -sf libnvidia-ptxjitcompiler.so.$VER $L/libnvidia-ptxjitcompiler.so.1
	ln -sf libnvidia-ml.so.$VER $L/libnvidia-ml.so.1	# symlinks live in /tmp: the store may be exFAT
	docker run --rm --device /dev/nvidiactl --device /dev/nvidia0 --device /dev/nvidia-uvm --device /dev/nvidia-uvm-tools \
		-v $L:/nv:ro -v "$S/pip:/root/.cache/pip" -v "$S/tgcache:/root/.cache/tinygrad" -v "$HERE/cuda/tg_test.py:/t.py:ro" -v "$S/tcc:/tcc:ro" \
		-e TCC_PATH=/tcc/libtcc.so -e LD_LIBRARY_PATH=/nv -e VER="$VER" -e EXTRA="$*" python:3.12-slim sh -c '
		pip install -q --root-user-action=ignore numpy https://github.com/tinygrad/tinygrad/archive/c7e0307261.tar.gz 2>&1 | grep -v notice | tail -1
		if [ "${VER%%.*}" = 470 ]; then
			F=$(python -c "import tinygrad.runtime.support.compiler_cuda as m; print(m.__file__)"); sed -i "s/else \"7.5\"))/else \"7.4\"))/" $F
			F=$(python -c "import tinygrad.runtime.ops_cuda as m; print(m.__file__)"); sed -i "s/cuStreamWaitValue32_v2/cuStreamWaitValue32/; s/cuStreamWriteValue32_v2/cuStreamWriteValue32/" $F; fi
		/nv/nvidia-smi -L; env DEV=CUDA $EXTRA python /t.py'
}

case "$1" in
	status) do_status ;;
	pull) do_pull ;;
	build) do_build ;;
	load) do_load ;;
	unload) do_unload ;;
	tg) do_tg $2 ;;
	auto)	grep -q 'mu.cuda=1' /proc/cmdline || exit 0
		mkdir -p "$HERE/reports"; { echo "== $(date '+%F %T') auto"; do_status; do_pull && do_build && do_load && do_tcc; } >> "$HERE/reports/cuda.log" 2>&1 ;;
	*) sed -n '2,24p' "$0"; exit 1 ;;
esac
