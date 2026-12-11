#!/bin/sh
# ext/gles2: GPU compute through GLES2/GLES3 on chips with no Vulkan or OpenCL (PLAN.md step 2, Dan 12/11). Matmul checked against
# numpy, float targets on GLES3 chips, packed RGBA8 on GLES 2.0-only chips (Ironlake). Writes reports/<host>.glcompute.txt.
cd "$(dirname "$0")" || exit 1; K=$(cd ../.. && pwd); R=$K/reports/$(hostname).glcompute.txt; mkdir -p "$K/reports"
N=${MU_GLC_N:-/dev/dri/renderD128}; rc=0
{ for s in "256 256 256 5" "1024 1024 1024 5"; do timeout 300 python3 -I glcompute.py "$N" $s || rc=$?; done; } 2>&1 | tee "$R"
grep -q " OK " "$R"
