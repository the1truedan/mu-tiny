#!/bin/sh
# ext/igpu: what the GPU still computes with no Vulkan or OpenCL (igpu_bench.py, Dan 12/09). Intel first, then AMD, then any GPU.
cd "$(dirname "$0")" && exec python3 igpu_bench.py --gpu "${MU_IGPU:-auto}" "$@"
