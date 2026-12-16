# What stops llama.cpp's Vulkan backend on old laptops, layer by layer (Dan 12/11: "disaggregate the llama.cpp patch")

hasvk16 was a **Mesa** patch (driver side). llama.cpp is the other half: it refuses any Vulkan device without
`storageBuffer16BitAccess` ("Unsupported device"), and its big dispatches trip old Intel GPUs' hang check. Each gate
below is a separate fix, on a separate side, opening a different set of machines.

| # | Gate | Who hits it | Fix side | Fix | Status |
|---|---|---|---|---|---|
| 1 | No Vulkan driver at all | Ironlake (E6410), Sandy Bridge, AMD TeraScale | Mesa (big) | media-pipeline compute, see `ext/ironlake-gpu/` | digging |
| 2 | Vulkan, but no 16-bit storage | Haswell (done), Ivy Bridge HD 2500/4000, Bay Trail (hasvk Gen7.0) | Mesa **or** llama.cpp | Mesa: hasvk16 for Haswell (`verx10 >= 75`, byte-scattered rw). Gen7.0 has no byte-scattered rw, so Mesa would emulate 16-bit loads as 32-bit loads + shifts (NIR lowering). llama.cpp: read the fp16 fields of quant blocks (`d`, `dmin` in Q4_K etc.) as `uint` + `unpackHalf2x16` instead of `float16_t`, so no 16-bit storage is needed | Haswell done 12/10 |
| 3 | GPU job longer than the hang check | Intel Gen7-9 (no mid-dispatch preemption) | mu-tiny **or** llama.cpp | mu-tiny: raise `/sys/class/drm/card*/engine/rcs0/heartbeat_interval_ms` (2500 ms default) at boot, then larger `-ub` (faster prompt reading). llama.cpp: cap work per dispatch on such devices automatically | `-ub 64` by hand today |
| 4 | Wrong GPU picked | dual-GPU laptops (Asus: picks GT 745M, HD 4400 is 3x faster at reading) | mu-tiny | pick by measured speed: `GGML_VK_VISIBLE_DEVICES=<fast iGPU>` alone. Layer split loses (see below) | **measured 12/11** |
| 5 | Slow shaders on old archs | Kepler via NVK (61% of FMA peak), Gen7 | llama.cpp | tune workgroup sizes / pick scalar paths per arch | not started |

## Gate 4 measured on the Asus (12/11, llama-bench pp512 / tg128 tok/s, `-ub 64`, one run each)
| Model (Q4_K_M) | HD 4400 alone | GT 745M alone | split GT:HD 1:3 | split 1:1 |
|---|---|---|---|---|
| LFM2.5 1.2B | **32.9 / 8.0** | 11.0 / 4.2 | 30.5 / 6.2 | 18.0 / 5.3 |
| Qwen3 1.7B | 23.3 / **5.1** | 7.7 / 2.9 | **23.8** / 4.2 | 13.6 / 3.7 |
- **llama.cpp skips the iGPU when a dGPU is present:** with both visible it logs `using device Vulkan0 (GT 745M)` only,
  so `-ts` does nothing. A split needs `-dev Vulkan0/Vulkan1`. llama-bench separates *tests* with `,` and per-device values
  with `/` (`-ts 1,3` = two single-device tests). The first 12/11 "both" rows were the GT 745M alone twice.
- **A split is slower than the HD 4400 alone** whenever the model fits: the slow GPU's layers add their time to every
  token. A split only makes sense for a model too big for one device (not the case here: the HD 4400 shares 8 GB RAM).
- So the mu-tiny fix for gate 4 is picking the faster GPU, not splitting.

## Which side to patch first
- **mu-tiny (3, 4):** no compiler work, ships in the kit, helps every Intel Gen7-9 and dual-GPU box. Cheapest win.
- **llama.cpp (2):** one change in the shared GLSL block definitions opens *every* Vulkan device without 16-bit
  storage, not just Intel; but it touches all dequant shaders and needs an upstreamable flag (keep fp16 path where
  supported). Check first whether upstream has already added a no-16-bit-storage path before writing one.
- **Mesa Gen7.0 (2):** helps only Ivy Bridge / Bay Trail; the 32-bit + shift emulation is the harder compiler change.

## Next steps
1. Heartbeat: on the Asus, `echo 10000 > .../rcs0/heartbeat_interval_ms`, rerun HD 4400 at `-ub 128/256/512`; if no
   hang and faster, add it to the stick's boot (with the value logged in the job report).
2. Speed-based GPU pick in `mu_job.sh`: on the Asus set `GGML_VK_VISIBLE_DEVICES` to the HD 4400 (the 12/11 numbers above).
3. Find an Ivy Bridge laptop for gate 2; read llama.cpp's current `ggml-vulkan.cpp` device check and `types.glsl`
   before choosing Mesa vs llama.cpp.
