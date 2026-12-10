#!/bin/sh
# ext/igpu: what the GPU still computes with no Vulkan or OpenCL (igpu_bench.py, Dan 12/09). Intel first, else the first GPU.
cd "$(dirname "$0")" && exec python3 igpu_bench.py --gpu "${MU_IGPU:-intel}" "$@"
