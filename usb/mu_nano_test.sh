#!/bin/sh
# mu_nano_test.sh: Julia-2-Nano (SupersonicLabs, Apache-2.0, 8 MB text model, plain C) on the same 16 AgentsView asks as
# the julia job (Dan 12/12, "julia's sisters on all tinys"). Runner nano_text_nhm = nano_text.c built static, -march=nehalem.
# Files (node-local, in the julia folder): nano_text_nhm, nano_text.bin, nano_items_test.bin, nano_targets.txt.
HERE=$(cd "$(dirname "$0")" && pwd); J=${MU_JULIA:-$HERE/../models/julia}; [ -s "$J/nano_text.bin" ] || J=/media/mu-user/julia
H=$(hostname); R=$HERE/reports/$H.nano.txt; mkdir -p "$HERE/reports"
for f in nano_text_nhm nano_text.bin nano_items_test.bin nano_targets.txt; do [ -s "$J/$f" ] || { echo "NANO $f not on this node ($J)" | tee "$R"; exit 0; }; done
B=/tmp/mu_nano; cp "$J/nano_text_nhm" $B && chmod +x $B	# MU-USER (exFAT) cannot run programs
echo "== $H $(date '+%F %T') cpu=$(grep -m1 'model name' /proc/cpuinfo | cut -d: -f2 | sed 's/^ *//')" | tee "$R"
best=$(python3 -I -c 'import subprocess,sys,time
b=[]
for i in range(5):
    t=time.perf_counter(); r=subprocess.run(sys.argv[1:4],stdout=open("/tmp/mu_nano.out","w"),stderr=open("/tmp/mu_nano.err","w")); b.append(time.perf_counter()-t)
    if r.returncode: print("FAIL"); sys.exit()
print(int(min(b)*1e6))' $B "$J/nano_text.bin" "$J/nano_items_test.bin")
[ "$best" = FAIL ] || [ -z "$best" ] && { echo "NANO run failed: $(tail -1 /tmp/mu_nano.err)" | tee -a "$R"; exit 1; }
picks=$(grep '^CHOICE' /tmp/mu_nano.out | awk '{printf "%s ", $2}'); n=$(echo $picks | wc -w)
right=$(echo "$picks|$(cat "$J/nano_targets.txt")" | awk -F'|' '{split($1,a," "); split($2,b," "); r=0; for(i in a) if(a[i]==b[i]) r++; print r}')
echo "NANO16 right $right/$n best of 5: $(( best / 1000 )) ms for $n items = $(( best / n )) us per decision ($(cat /tmp/mu_nano.err /tmp/mu_nano.out | grep -m2 -E 'weights|working' | tr '\n' ' '))" | tee -a "$R"
