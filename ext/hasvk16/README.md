# hasvk16: 16-bit storage on Haswell (HD 4400) for llama.cpp's Vulkan backend

llama.cpp's Vulkan backend refuses any GPU without `storageBuffer16BitAccess` ("Unsupported device"). Mesa's Haswell
driver (hasvk) switched that on only for Broadwell (`ver >= 8`). Haswell's compiler (elk) already has every piece that
storage-only 16-bit needs, so the patch only moves the gate to `verx10 >= 75` (3 lines, `hsw_16bit_storage_step1.patch`
against Mesa 26.1.6). No `shaderFloat16`, no `shaderInt16`: llama.cpp keeps its 32-bit math path.

| 16-bit operation | elk on Haswell |
|---|---|
| load | byte-scattered read (`elk_dp_byte_scattered_rw_desc`: `verx10 >= 75`) + MOV of the low half |
| store | byte-scattered write |
| half -> float | `F16TO32` (elk_fs_builder Gen 7 branch, W-typed source) |
| 16-bit int -> 32 | MOV with W/UW types |

## Results, Asus i7-4500U HD 4400 (Dan 12/10)
- Step 1 (default batch): model loaded, then `GPU HANG ... Resetting rcs0 for stopped heartbeat` (i915 heartbeat 2500 ms;
  Gen 7 cannot preempt a running compute job).
- Step 2, `-ub 64`: Qwen3 0.6B pp512 66.3 / tg128 11.3 tok/s, LFM2.5 1.2B 29.9 / 7.1 tok/s, no new hang
  (GT 745M on NVK, same -ub 64: 21.1 / 7.7 and 11.0 / 4.2).
- Correct: greedy 48 tokens, Qwen3 0.6B HD 4400 == CPU word for word; LFM2.5 HD 4400 == GT 745M (NVK) word for word,
  both differ from the CPU after 2 words (CPU dot products use 8-bit activations).

## Build and use
Built in alpine:3.24 on Tower (`/mnt/ai-data/build/mesa_tools_2026-12-03/build_hsw16.sh`, LLVM 22.1.3; the 12/03
build_shim setup had failed with "CLC requires LLVM"). The .so (21 MB) is not in git: Asus stick
`/media/mudata/decks/hasvk16/`. Run inside mu/llm-vk:edge with `-v <dir>:/hsw:ro -e VK_DRIVER_FILES=/hsw/hsw16.json`
and `llama-bench ... -ub 64`.

## In the llm-vk deck (Dan 12/10)
`mu/llm-vk:edge` = `Dockerfile.llm-vk-base` (alpine:edge, llama-bench/cli/server + libggml-vulkan, Mesa 26.3.2 RADV, NVK,
hasvk) + `Dockerfile.llm-vk` (the patched hasvk copied over `/usr/lib/libvulkan_intel_hasvk.so`, the path Mesa's ICD json
names). Built on the NUC (Tower's Docker disk is full), saved as `mu-llm-vk-edge.tar.gz` (163 MB, sha256 b8d8f84775b77d42...)
on the Asus stick `/media/mudata/decks/`; load with `gunzip -c ... | docker load`. Checked on the Asus with no override:
HD 4400 `storageBuffer16BitAccess = true`, Qwen3 0.6B 66.2 / 11.3 tok/s with `GGML_VK_VISIBLE_DEVICES=1 ... -ub 64`
(llama.cpp picks the dedicated GT 745M by default when both are present).
