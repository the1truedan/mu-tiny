#!/bin/sh
# patch_matrix.sh: is the NAK lmem fix robust? Runs inside a container on the GPU box (Dan 11/29).
#   alpine: python:3.12-alpine (musl, gcompat + shim, like mu-tiny)   debian: python:3.12-slim-trixie (glibc, + torch CPU)
# Variants on tinygrad master @ TG_COMMIT:  none = upstream as is   A = lmem_size 2 MB floor (the PR)
#                                           B = skip local-memory setup when lmem_size is 0 (the smaller alternative)
# Per variant: tg_test.py, slm_probe.py, test_tiny, custom_kernel, dtype_alu; debian adds test_ops (torch reference) and a CPU control.
# Host: docker run --rm --device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm \
#   -v ~/mu-tiny:/t:ro -v tg_work:/work IMAGE sh /t/tests/patch_matrix.sh alpine|debian
set -u
MODE=${1:-alpine}; C=${TG_COMMIT:-c7e0307261}; mkdir -p /work; cd /work
say() { echo "### $(date +%T) $*"; }
if [ "$MODE" = alpine ]; then
	apk update -q; apk add -q git gcompat libstdc++ llvm-libs >/dev/null 2>&1
	apk add -q -t .sb gcc musl-dev >/dev/null 2>&1 && gcc -O2 -shared -fPIC -o /usr/lib/libglibcshim.so /t/glibcshim.c && apk del -q .sb
	apk add -q "clang$(ls /usr/lib/libLLVM*.so* | head -1 | sed 's/[^0-9]*\([0-9]*\).*/\1/')" || apk add -q clang
	export LLVM_PATH=$(ls /usr/lib/libLLVM*.so* | head -1) LD_PRELOAD="/lib/libgcompat.so.0 /usr/lib/libglibcshim.so"
else
	apt-get update -qq >/dev/null && apt-get install -y -qq git clang libllvm19 >/dev/null 2>&1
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
# Every step writes a raw log to $LOGS and its own exit status decides PASS/FAIL (no pipes around the test command).
# "none" is expected to fail at launch, so a pass there is the surprise. EXPECT "control" = the failed tests must be exactly the ones that fail on the CPU control run.
LOGS=${LOGS:-/work/logs}; mkdir -p "$LOGS"; FAILS=0
step() { # step NAME EXPECT TIMEOUT cmd...   EXPECT: pass | fail | control
	n=$1; e=$2; t=$3; shift 3; l="$LOGS/$MODE.$n.log"
	timeout "$t" "$@" >"$l" 2>&1; rc=$?
	if [ $rc = 0 ]; then r=pass; else r=fail; fi
	if [ "$e" = control ]; then # rc 0/1 only: a crash or timeout is never "the same failures"
		c="$LOGS/$MODE.control_cpu_${n#*.}.log"; ids() { grep -oE '^(FAILED|ERROR) [^ ]+' "$1" | sort; }
		if [ $rc -le 1 ] && [ -s "$c" ] && grep -qE '[0-9]+ passed' "$l" && [ "$(ids "$l")" = "$(ids "$c")" ]; then r=control; fi
	fi
	if [ $r = "$e" ]; then w=OK; else w=UNEXPECTED; FAILS=$((FAILS+1)); fi
	say "$w $n rc=$rc (expected $e): $(grep -E 'RESULT|SLM_PROBE|passed|failed|Error' "$l" | tail -1 | cut -c1-170)"
	grep -E '^(FAILED|ERROR) ' "$l" | cut -c1-150 | head -25
}
PT="python -m pytest -q -p no:cacheprovider"
if [ "${CONTROL:-1}" = 1 ] && [ "$MODE" = debian ]; then # which test_ops failures have nothing to do with the GPU?
	git checkout -q -- "$F"; DEV=CPU:LLVM; export DEV; step control_cpu_test_ops fail 5400 $PT test/runtime/test_ops.py; step control_cpu_custom_kernel pass 1800 $PT test/runtime/test_custom_kernel.py; DEV="NV:NAK;CPU:LLVM"
fi
for v in ${VARIANTS:-none A B}; do
	variant "$v"; e=pass; [ "$v" = none ] && e=fail
	step "$v.tg_test" $e 300 python /t/tests/tg_test.py
	step "$v.slm_probe" $e 900 python /t/tests/slm_probe.py
	step "$v.test_tiny" $e 1200 $PT test/test_tiny.py
	[ "$v" = none ] && continue
	step "$v.custom_kernel" pass 1800 $PT test/runtime/test_custom_kernel.py
	step "$v.dtype_alu" pass 3600 $PT test/runtime/test_dtype_alu.py
	[ "$MODE" = debian ] && step "$v.test_ops" control 5400 $PT test/runtime/test_ops.py   # needs torch: no musl package found, so glibc only
done
git checkout -q -- "$F"; say "PATCH_MATRIX_DONE $MODE unexpected=$FAILS"; [ "$FAILS" = 0 ]
