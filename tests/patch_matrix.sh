#!/bin/sh
# patch_matrix.sh: is the NAK lmem fix robust? Runs inside a container on the GPU box (Dan 11/29).
#   alpine: python:3.12-alpine (musl, gcompat + shim, like tinydocker)   debian: python:3.12-slim-trixie (glibc, + torch CPU)
# Variants on tinygrad master @ TG_COMMIT:  none = upstream as is   A = lmem_size 2 MB floor (the PR)
#                                           B = skip local-memory setup when lmem_size is 0 (the smaller alternative)
# Per variant: tests/tg_test.py (matmul vs numpy), test/test_tiny.py; debian adds test/runtime/test_ops.py (torch reference)
# and test/device/nv/. Host: docker run --rm --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm \
#   -v ~/tinydocker:/t:ro -v tg_work:/work IMAGE sh /t/tests/patch_matrix.sh alpine|debian
set -u
MODE=${1:-alpine}; C=${TG_COMMIT:-c7e0307261}; mkdir -p /work; cd /work
say() { echo "### $(date +%T) $*"; }
if [ "$MODE" = alpine ]; then
	apk add -q git gcompat libstdc++ llvm-libs >/dev/null 2>&1
	apk add -q -t .sb gcc musl-dev >/dev/null 2>&1 && gcc -O2 -shared -fPIC -o /usr/lib/libglibcshim.so /t/glibcshim.c && apk del -q .sb
	export LLVM_PATH=$(ls /usr/lib/libLLVM*.so* | head -1) LD_PRELOAD="/lib/libgcompat.so.0 /usr/lib/libglibcshim.so"
else
	apt-get update -qq >/dev/null && apt-get install -y -qq git libllvm19 >/dev/null 2>&1
	export LLVM_PATH=$(ls /usr/lib/x86_64-linux-gnu/libLLVM*.so* | head -1)
fi
[ -d tg ] || git clone -q https://github.com/tinygrad/tinygrad.git tg
cd tg && git fetch -q origin && git checkout -q -f "$C" && say "tinygrad $(git log -1 --format='%h %cd' --date=short) mode $MODE llvm $LLVM_PATH"
pip install -q -e . numpy pytest hypothesis 2>&1 | grep -v -i notice | tail -2
SP=$(python -c 'import site;print(site.getsitepackages()[0])')
if [ "$MODE" = alpine ]; then
	pip -q install --no-deps --target "$SP" --platform manylinux_2_32_x86_64 --only-binary=:all: 'tinymesa==25.2.7.2' 2>&1 | grep -v -i notice | tail -1
else
	pip -q install 'tinymesa==25.2.7.2' 2>&1 | grep -v -i notice | tail -1
	pip -q install torch --index-url https://download.pytorch.org/whl/cpu 2>&1 | grep -v -i notice | tail -1
fi
export DEV="NV:NAK;CPU:LLVM"  # CPU-side kernels through libLLVM, so no clang (Dan 11/30 "thin it up")
F=tinygrad/runtime/ops_nv.py
variant() {
	git checkout -q -- "$F"
	case $1 in
		A) sed -i 's/^\(    self.lmem_size = \)\(self.lmem_per_tpc \* .*\)$/\1max(0x200000, \2)/' "$F" ;;
		B) sed -i 's/^    if not self.qmds:$/    if not self.qmds and self.lmem_size:/' "$F" ;;
	esac
	say "variant $1: $(git diff --numstat -- "$F" | awk '{print "+"$1" -"$2}') $(git diff -U0 -- "$F" | grep '^+ ' | sed 's/^+ *//' | cut -c1-90)"
}
for v in ${VARIANTS:-none A B}; do
	variant "$v"
	say "$v tg_test";   timeout 300 python /t/tests/tg_test.py 2>&1 | grep -E 'RESULT|matmul|Error|assert' | tail -3
	say "$v test_tiny"; timeout 1200 python -m pytest test/test_tiny.py -q -p no:cacheprovider 2>&1 | tail -2
	if [ "$MODE" = debian ] && [ "$v" != none ]; then
		say "$v test_ops"; timeout 5400 python -m pytest test/runtime/test_ops.py -q -p no:cacheprovider --maxfail=50 2>&1 | grep -E '^(FAILED|ERROR)|passed|failed' | tail -25
		say "$v device/nv"; timeout 600 python -m pytest test/device/nv -q -p no:cacheprovider 2>&1 | tail -3
	fi
done
git checkout -q -- "$F"; say "PATCH_MATRIX_DONE $MODE"
