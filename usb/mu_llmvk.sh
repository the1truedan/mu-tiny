#!/bin/sh
# mu_llmvk.sh: GPU LLM speed race (Dan 12/11): llama.cpp on every Vulkan GPU of this node (Mesa only, no vendor install) against the CPU,
# in the mu/llm-vk:edge deck (alpine:edge llama-bench + libggml-vulkan + RADV/NVK/hasvk, hasvk16 patch for Haswell HD 4400: ext/hasvk16).
# Qwen3 0.6B Q4_K_M by default (MU_LLMVK_MODELS="qwen3-0.6b-q4_k_m.gguf qwen3-1.7b-q4_k_m.gguf"), -p 512 -n 128 -r 2, -ub 64 on Haswell and NVK Kepler
# (a bigger batch hangs the i915 ring / times out the nouveau channel). Writes reports/<host>.llmvk.txt: one "LLMVK <model> <device>: pp512 P tok/s, generate G tok/s"
# line per device, plus the CPU line. mu_caps.py turns them into the "llama.cpp vulkan" tool and measured.llm lines the race beacon reads.
K=$(cd "$(dirname "$0")" && pwd); H=$(hostname); R=$K/reports; mkdir -p "$R"; OUT=$R/$H.llmvk.txt; IMG=mu/llm-vk:edge
MODELS=${MU_LLMVK_MODELS:-qwen3-0.6b-q4_k_m.gguf}; T=$(nproc); E=/tmp/llmvk.err
MD=; for d in /media/mu-user/models /media/mudata/models "$K/../models"; do [ -d "$d" ] && { MD=$d; break; }; done
for d in /media/mu-user/models /media/mudata/models "$K/../models"; do [ -s "$d/$(echo $MODELS | cut -d' ' -f1)" ] && { MD=$d; break; }; done
echo "== llmvk on $H, $(date '+%F %T'), models in $MD"
if ! docker image inspect $IMG >/dev/null 2>&1; then
	t=$(ls /media/mudata/decks/mu-llm-vk-edge.tar.gz 2>/dev/null); [ -n "$t" ] || { echo "LLMVK none: no $IMG image and no deck tar"; exit 1; }
	gunzip -c "$t" | docker load | tail -1
fi
HOLD=$(sh "$K/mu_hold.sh" hold $$ 2>/dev/null)
# docker's CPU is not in mu_watch's process tree, so a run that follows a GPU error line would read as a stall after 60 s: heartbeat
( while :; do sleep 20; echo "llmvk running"; done ) & HB=$!
bench() {	# bench DEVICE_INDEX|cpu MODEL EXTRA...: prints "pp tg" or nothing; the device line goes to $E
	i=$1; m=$2; shift 2
	if [ "$i" = cpu ]; then env=; a="-ngl 0 -dev none"; dri=; else env="-e GGML_VK_VISIBLE_DEVICES=$i"; a="-ngl 99"; dri="--device /dev/dri"; fi
	docker run --rm $dri $env -v "$MD:/b:ro" $IMG llama-bench -m "/b/$m" $a -t "$T" -p 512 -n 128 -r 2 -o md "$@" 2>"$E" |
		awk -F"|" 'NF>4{t=$(NF-2); gsub(/ /,"",t); split($(NF-1),v," ")} t=="pp512"{p=v[1]} t=="tg128"{g=v[1]} END{if(p!=""&&g!="")printf "%.1f %.1f\n",p,g}'; }
: > "$OUT.new"
docker run --rm --device /dev/dri $IMG llama-bench --list-devices 2>&1 | grep -a "^ggml_vulkan: [0-9] =" > /tmp/llmvk.dev
for m in $MODELS; do
	[ -s "$MD/$m" ] || { echo "LLMVK $m missing in $MD" >> "$OUT.new"; continue; }
	n=${m%%-q4*}
	c=$(bench cpu "$m"); [ -n "$c" ] && echo "LLMVK $n cpu: pp512 ${c% *} tok/s, generate ${c#* } tok/s" >> "$OUT.new" || echo "LLMVK $n cpu failed: $(grep -ai 'error\|fail' $E | head -1 | cut -c1-120)" >> "$OUT.new"
	for i in $(sed -n 's/^ggml_vulkan: \([0-9]\) = .*/\1/p' /tmp/llmvk.dev); do
		dev=$(grep -a "^ggml_vulkan: $i = " /tmp/llmvk.dev | sed "s/^ggml_vulkan: $i = //; s/ | .*//" | cut -c1-60)
		case $dev in *llvmpipe*|*lavapipe*) continue ;; esac
		ub=; case $dev in *Haswell*|*HSW*|*"HD Graphics 4"*|*NVK*) ub="-ub 64" ;; esac
		g=$(bench $i "$m" $ub)
		if [ -n "$g" ]; then echo "LLMVK $n $dev: pp512 ${g% *} tok/s, generate ${g#* } tok/s ${ub:+($ub)}" >> "$OUT.new"
		else echo "LLMVK $n $dev failed: $(grep -ai 'error\|fail\|lost\|hang' $E | head -1 | cut -c1-120)" >> "$OUT.new"; fi
	done
done
kill $HB 2>/dev/null
[ "$HOLD" = held ] && sh "$K/mu_hold.sh" release $$
cat "$OUT.new"; mv "$OUT.new" "$OUT"
