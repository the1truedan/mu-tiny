#!/bin/sh
# release_gpu_check.sh IMAGE [RUNS]: tinygrad's own GPU tests run INSIDE a built mu-tiny image on the MRGPU 4060 Ti,
# before a release tag (Dan 12/14: "re-run on that image before release").
# Bar (README, #18356 fix): test_custom_kernel 84 passed / 0 failed on every run; test_tiny 20 of 20; tg_test smoke ok.
# Test files come from the pinned tinygrad checkout in the tg_work_alpine volume (patch_matrix.sh made it); only test/ is
# copied in, so the import is the image's own patched tinygrad (printed in the log). pytest + hypothesis are mounted from
# ~/bench/release_check/pylib, never baked into the image.
# Clean card: steam-headless, magnitude, manager-nvidia-exporter stopped with restart=no, put back as found at the end
# (same as grokcode prototypes/nvdriver_lab/rtprobe/queue_kab_4060.sh).
set -u
I=${1:?image}; RUNS=${2:-3}; C=c7e030726128997280bef5e7c5a25ffec5cd6616
O=$HOME/bench/release_check/${I#*:}_$(date +%Y%m%d_%H%M); mkdir -p $O; Q=$O/queue.log
echo "image $I $(docker image inspect $I -f '{{.Id}}' | cut -c1-19) revision $(docker image inspect $I -f '{{index .Config.Labels "org.opencontainers.image.revision"}}')" > $Q
R=$O/GPU_STOPPED.txt; : > $R
for c in steam-headless magnitude manager-nvidia-exporter; do
  p=$(docker inspect -f '{{.HostConfig.RestartPolicy.Name}}' $c 2>/dev/null) || continue
  r=$(docker inspect -f '{{.State.Running}}' $c)
  echo "$c restart=$p running=$r" >> $R
  docker update --restart=no $c >/dev/null; [ "$r" = true ] && docker stop -t 30 $c >/dev/null
done
restore() { while read c rest; do p=${rest#restart=}; p=${p%% *}; r=$(echo "$rest" | sed -n 's/.*running=\([a-z]*\).*/\1/p')
  docker update --restart=$p $c >/dev/null; [ "$r" = true ] && docker start $c >/dev/null; echo "restored $c restart=$p running=$r"; done < $R; }
trap 'restore >> $Q 2>&1' EXIT
sleep 5; echo "compute apps after stop: $(nvidia-smi --query-compute-apps=pid,process_name --format=csv,noheader | tr '\n' ';')" >> $Q
echo "other heavy procs: $(ps -eo pcpu,comm --sort=-pcpu | awk 'NR>1 && $1>20' | tr '\n' ';') load: $(cut -d' ' -f1-3 /proc/loadavg)" >> $Q
DEVS="--device /dev/nvidia0 --device /dev/nvidiactl --device /dev/nvidia-uvm"
# The image ships without pip (removed in the Dockerfile), so pytest + hypothesis go into a mounted dir from stock python:3.12-alpine.
P=$HOME/bench/release_check/pylib; [ -d $P/pytest ] || docker run --rm -v $P:/p python:3.12-alpine pip install -q --no-cache-dir --target /p pytest hypothesis 2>&1 | grep -vi notice | tail -2
docker run --rm $DEVS -v tg_work_alpine:/work:ro -v $O:/o -v $P:/pylib:ro -e PYTHONPATH=/pylib:/opt/tg/gpt2 -e RUNS=$RUNS -e C=$C --entrypoint sh $I -c '
  [ "$(cat /work/tg/.git/HEAD)" = "$C" ] || { echo "checkout is not $C"; exit 2; }
  mkdir -p /w && cp -r /work/tg/test /w/ && cd /w
  echo "tinygrad from: $(python -c "import tinygrad;print(tinygrad.__file__)")  DEV=$DEV"
  echo "lmem patch: $(grep -c "lmem_size = max(0x200000" $(python -c "import tinygrad.runtime.ops_nv as m;print(m.__file__)"))  nir patch: $(grep -c "is not Ops.AFTER else" $(python -c "import tinygrad.renderer.nir as m;print(m.__file__)"))"
  echo "## smoke: $(python /opt/tg/tg_test.py 2>&1 | grep -E "RESULT|ok=" | tail -1 | cut -c1-160)"
  PT="python -m pytest -q -p no:cacheprovider"
  timeout 1800 $PT test/test_tiny.py > /o/test_tiny.log 2>&1; echo "## test_tiny rc=$?: $(tail -1 /o/test_tiny.log)"
  i=1; while [ $i -le $RUNS ]; do
    timeout 1800 $PT test/runtime/test_custom_kernel.py > /o/custom_kernel_$i.log 2>&1
    echo "## test_custom_kernel run $i rc=$?: $(tail -1 /o/custom_kernel_$i.log)"; grep -E "^(FAILED|ERROR) " /o/custom_kernel_$i.log | cut -c1-150 | head -10
    i=$((i+1)); done' >> $Q 2>&1
echo RELEASE_CHECK_DONE >> $Q
