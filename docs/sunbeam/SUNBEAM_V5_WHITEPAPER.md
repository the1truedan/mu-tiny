# ☀️ SUNBEAM v5: a kernel search that starts from many places at once

**Version 3 · written 2026-12-14 (v2 added the v6 triangle, §6; v3 adds v7–v9, the Kepler register ceiling and run-to-run variation, §6.1–6.4) · mu-tiny 0.2.2 · tinygrad `c7e0307261`**
Idea: Dan Adams (@the1truedan). Code: [`tg/sunbeam.py`](../../tg/sunbeam.py), 332 lines, a drop-in replacement for tinygrad's `beam_search`. tinygrad itself is not forked.

Every number below was measured on our own cards. Where we didn't run something, we say "not run".

---

## 🔎 TL;DR

| Card | Matmul, BEAM=2 | Matmul, SUNBEAM v5 | Token speed, BEAM=2 | Token speed, SUNBEAM v5 |
|---|---|---|---|---|
| RTX 4060 Ti (Ada), NV:PTX, 120 s | 5,680 GFLOPS | **8,867 (+56%)** | **152.3 tok/s** | 148.4 (−3%) |
| RTX 4060 Ti, CUDA (libcuda) | 7,015 | 7,199 (+3%) | **114.4** | 107.6 (−6%) |
| RTX 4060 Ti, NV:NAK (Mesa only) | 4,426 | **7,226 (+63%)** | 132.8 | **144.7 (+9%)** |
| Quadro P2000 (Pascal), 720 s | 1,183 | **1,301 (+10%)** | **56.1** | 53.4 (−5%) |
| GT 745M (Kepler), 360 s | 109 | **131 (+20%)** | 27.5 | 26.6 (−3%) |
| GT 745M, 720 s | 109 | 131 | 27.5 | **28.1 (+2%)** |

- **Matmul (fp32):** SUNBEAM v5 beats tinygrad's BEAM=2 on all three GPU generations, as long as the search budget is big enough for the card. The card's speed decides how much budget is enough (see §4).
- **Token speed (GPT-2):** the matmul win mostly doesn't carry over. Only NAK on the 4060 Ti shows a clear token gain.
- **v6 triangle pivot (§6):** on the 4060 Ti it averaged 9,013 GFLOPS over two runs, against v5's 8,323 (+8%), with a high of 9,062. On the GT 745M at 720 s it tied v5 (131.9 vs 132.2), and on the P2000 it lost by 7% (1,214.8 vs 1,310.8).

Matmul is a 4096×4096 fp32 matmul, except 2048 on the GT 745M. Each figure is the median of 10 runs with a sync after each one, and every result matched numpy. That check covers only the kernels in these runs; it is not a proof for other shapes. Token speed is tinygrad's own `examples/gpt2.py` with greedy decoding over 64 tokens: gpt2-medium on the 4060 Ti and P2000, and gpt2 (124M) on the 2 GB GT 745M.

---

## 🧭 1. The problem: BEAM searches out from a single starting point

tinygrad's BEAM search starts from one kernel, its default. Each step, it tries every small change it is allowed to make, times each result on the card, and keeps the k fastest. That makes it a measured search, not a guess, but it is **local**: it only ever takes small steps away from where it started.

Small steps miss layouts that are far away. On the 4060 Ti, widening BEAM from 2 to 4 to 8 gave 5,759 → 6,326 → 7,751 GFLOPS (NV:PTX, 4096, first runs). cuBLAS, NVIDIA's own library, reaches 12,300 on the same card. The gap is too big for a wider beam to close.

The question behind SUNBEAM: *"beam width is the maths, but it is still starting from the point ... shall not a flood of beams from all directions of known and unknown origin."*

## 🌻 2. The logic, piece by piece

![SUNBEAM v5 flow](sunbeam_v5_flow.svg)

Diagram: [SVG](sunbeam_v5_flow.svg) · [PNG](sunbeam_v5_flow.png) · [.mmd source](sunbeam_v5_flow.mmd)

| Piece | What it does | Where the idea comes from |
|---|---|---|
| **Seeds from many origins** | 32 starting kernels: the raw kernel, tinygrad's hand-coded heuristic, 6 CUTLASS-style tiles (LOCAL 8–32 × UPCAST 2–4 on the two output axes), and 24 golden-angle walks out from the first two | Sunflower seed packing (Vogel 1979): the golden angle spreads points without clumping |
| **Fibonacci shells** | Shell r expands the F(r) fastest kernels (1, 2, 3, 5, 8 …, capped at the BEAM width), so the beam widens like a spiral | Shell growth: constant-ratio expansion |
| **Self-similar repeat** | The two best kernels each try their last change again, one size up | Self-similar growth (D'Arcy Thompson); GEMM tiles nest the same way: block > warp > thread |
| **Re-spiral instead of stopping** | After 2 shells with no gain, start a fresh spiral from the best kernel rather than quit; it runs until `SUNBEAM_SEC` | "do my spirals for the full duration ... let the math find the path" |
| **Phyllotaxis re-spirals (1–2)** | Two families of arms winding in opposite directions, sized as consecutive Fibonacci numbers (5/8 → 8/13 → 13/21, at most 34 arms); the family that made the last gain gets more arms; narrow arms start from the best, wide arms from the far edge | Pinecone and sunflower spirals; buckling (Shipman & Newell) |
| **Tile scaling (3+, new best)** | Each split factor of the best recipe ×2 and ÷2, plus moving one factor of 2 from one split to another (same tile volume, new shape: 16×8 → 8×16). Recipes that give the same kernel shape are timed once | v1–v4 logs: every winner was the heuristic's 4×4 register block plus "double the tile" |
| **Opposition climb (3+, same best)** | When stuck, start from kernels 5% → 10% → 20% → 40% *slower* that are built least like the current winners, try the moves the winners rarely use first, add a random turn, then come back down | "go upwards not downwards ... based on opposition indicators of success" |
| **Physics guard** | Drops any kernel whose time implies more than 1.25× the card's peak FLOPS or bandwidth; between 1.0× and 1.25× it is kept and logged as a "spacetime bend?" | A kernel that is faster than the hardware can go is skipping its work (§5.3) |
| **Launch guard** | Every candidate must fit tinygrad's upcast/local limits and ≤ 1,024 threads per block, checked before compile and again on the compiled launch size | A kernel that never launched times as fast (§5.4) |

Every candidate's score is its **measured time on the card**, the same as BEAM. The best recipe goes into tinygrad's disk cache, so later ("warm") runs skip the search.

## 📈 3. Where the wins came from (search logs)

| Card, budget | Start (shell 0) | After phyllotaxis 1–2 | After tile scaling / climb | Kernels timed |
|---|---|---|---|---|
| 4060 Ti NV:PTX, 120 s | 21.4 ms | 21.4 ms (no gain) | 16.1 ms (scaling, re-spiral 3) → 15.6 (climb descent) → **13.8 ms** (scaling, re-spiral 6) | 373 |
| P2000, 360 s | 146.4 ms | **99.3 ms** | 94.7 ms (scaling, re-spirals 3–6) | 344 |
| P2000, 720 s | 146.9 ms | 98.9 ms | 98.8 → **84.8 ms** in the first shell after the 40% climb → 82.0 ms (scaling) | 604 |
| GT 745M, 360 s | 347.4 ms | **145.6 ms** | 127.9 ms (scaling, re-spiral 3) | 212 |
| GT 745M, 720 s | 346.8 ms | 145.6 ms | 126.4 ms (scaling, re-spirals 3–4); the climbs found nothing | 528 |

These times are from the search's own timer, so compare them only within a row (see §5.6).

## ⏱️ 4. Why "SUNBEAM loses on Pascal/Kepler" was a budget problem

`SUNBEAM_SEC` is a wall-clock budget, but a slow card times far fewer kernels in the same time:

| P2000 budget | Kernels timed | Furthest it got | GFLOPS |
|---|---|---|---|
| 120 s | 47 | shell 0, never reached a re-spiral | 1,053 |
| 360 s | 344 | re-spiral 6 | 1,182 (ties BEAM=2's 1,183) |
| 720 s | 604 | re-spiral 12 | **1,301** |

In 120 s the 4060 Ti timed 373 kernels and the P2000 timed 47. Every gain beyond the seeds came from a re-spiral, and the 120 s P2000 run never reached one. **Rule of thumb from these runs: give the search enough time to time about 300 kernels.** That took 120 s on the 4060 Ti, 360 s on the GT 745M, and 720 s on the P2000. The P2000 at 360 s timed 344 kernels and only tied BEAM=2, so this is a starting point, not a law.

Cost: BEAM=2's searches took 782 s on the P2000 and 769 s on the GT 745M. SUNBEAM matched or beat it in 730 s and 387 s.

---

## 🤯 5. "WTH, it worked?!" disclosure

Here is what surprised us, what we got wrong on the way, and what we still don't know.

**5.1 On the fastest card, the nature-shaped part found nothing.** On the 4060 Ti, phyllotaxis re-spirals 1–2 gave no gain. The win came from scaling tinygrad's *own* heuristic recipe (4×4 register blocking) to bigger tiles and reshuffling them, plus one gain from the opposition climb. On the two older cards the spirals did the heavy lifting: the GT 745M went from 347 to 146 ms and the P2000 from 146 to 99 ms before tile scaling started. We didn't expect it to split by GPU generation.

**5.2 Climbing to a worse kernel found the better valley.** On the P2000 at 720 s, re-spirals 4–7 found nothing. The 40% climb started from kernels up to 40% slower than the best, and the very next shell dropped the best time from 98.8 to 84.8 ms, a 14% jump and the biggest of the run. The idea of going up instead of down is old (random restarts, annealing), but we did not expect the biggest gain of a 12-minute search to come from deliberately starting worse.

**5.3 v1 "measured" 21,287 GFLOPS on a ~3,500 GFLOPS card.** It had tuned the random-input kernels too, and picked one that writes zeros. All-zero inputs made the numpy check pass with an error of exactly 0, and the matmul kernel skipped most of its loop. We caught it because the mean output was 0. The fixes were the physics guard, numpy-generated inputs, and a last-run recheck. **One open question:** an optimization sequence that BEAM never reaches produced a silently wrong kernel. It may be a tinygrad bug. Not reproduced yet.

**5.4 Kernels that never ran looked fast.** SUNBEAM's own moves (self-similar repeat, tile ×2, CUTLASS seeds, cache replay) apply changes directly and skipped tinygrad's thread limits. On Pascal one pick stacked 8 × 16 × 16 = 2,048 threads per block, and the CUDA launch status isn't read during timing. So a kernel that never launched timed as fast and left its output unchanged. An after-the-fact check found 13 of 135 v5 picks over the limit. The launch guard now drops them: 38 in the 4060 Ti run, 64 in the P2000 720 s run, 27 in the GT 745M 720 s run. After the fix, the launch check passed 127 of 127.

**5.5 Matmul wins aren't token wins.** A +10% to +20% matmul gain turned into −5% to +2% on GPT-2. GPT-2 runs dozens of different kernels (39 were searched on the GT 745M), and the matmul we benchmark is only one shape. Not tested: which kernels lost time. The one clear token win (NAK, +9%) is on the stack where tinygrad's default kernels were weakest (61 tok/s plain).

**5.6 The search's timer and the benchmark disagree in absolute terms.** The P2000's best of 82.0 ms implies about 1,676 GFLOPS, but the benchmark measured 1,301. The 4060 Ti's 13.8 ms implies about 9,970, against 8,867 measured. They run under different conditions (the search clears L2 and can use a smaller test size), so they rank kernels and don't measure speed. Every GFLOPS figure in this paper comes from the benchmark.

**5.7 What we haven't run yet:**
- More than one run per budget on the P2000 and GT 745M. Each budget ran once, and the GT 745M's 360 s and 720 s both landed on 131 GFLOPS.
- BEAM=8 on the older cards. The comparison there is against BEAM=2.
- An equal-time comparison on token speed.
- Shapes other than square 4096/2048 matmuls.
- Searching all of GPT-2 cold takes hours, because `SUNBEAM_SEC` is spent on each kernel. On the GT 745M, the 360 s GPT-2 run took 2 h 49 min of wall time in all (39 kernels searched).

**5.8 Who did what.** The idea came from someone who isn't a compiler engineer, and it was framed in sunflowers and seashells. The code was written with an AI assistant. The benchmark, the guards and these numbers are what we trust. The metaphors are how we found the moves to try.

---

## 🔺 6. v6, "third time's the charm": the triangle pivot (2026-12-14)

**The idea (Dan Adams):** "All things thrive at thrice" (James Kelly, *Scottish Proverbs*, 1721). Re-spiral 3 is where v5 made its gains, so make the third spiral start from a deduced point. Treat the start (point 1) and the spiral's success (point 2) as two corners of an equilateral triangle, then start re-spiral 3 from the third corner with the same upward spiral.

**How v6 builds it:**
- **Kernels as points.** Each kernel recipe becomes a point in tile space: for each original axis and tile type (register tile UPCAST/UNROLL, thread tile LOCAL/GROUP), the log2 of its total split. tinygrad gives every split range a new id, so v6 traces each split back to the axis it came from by replaying the recipe.
- **P1 and P2.** P1 is the best kernel from shell 0, or the raw kernel if nothing has moved since then. P2 is the best kernel going into re-spiral 3.
- **The corners.** The third corners sit at the midpoint ± (√3/2)·|P2−P1|, along every tile direction made perpendicular to P1→P2. Each corner is rounded to powers of 2 and built register tiles first, then thread tiles (the heuristic's order). It is built once on its own and once with P2's other changes added.
- **The spiral up.** The next shell expands the two fastest corners. Tile scaling moves to re-spiral 4.
- **The log** says `triangle ... NEW BEST` or `same best`, and prints both points.

Code: `SUNBEAM_V=6` in the lab copy of `sunbeam.py`; it is not in the 0.2.2 image yet. Same benchmark as above. Every run matched numpy.

| Card, budget | Run | Re-spiral 3 | Best kernel (search timer) | Kernels timed | Matmul GFLOPS |
|---|---|---|---|---|---|
| 4060 Ti NV:PTX 4096, 120 s | v6 #1 | triangle: same best (corner 22.5 ms vs 21.4) | 13.77 ms by 76 s → 13.24 | 431 | **9,062** |
| | v6 #2 | triangle: same best | 13.75 ms by 78 s → 13.25 | 453 | 8,964 |
| | v5 #1 | tile scaling: 16.2 ms | stuck at 15.4 ms | 377 | 7,830 |
| | v5 #2 | tile scaling: 16.2 ms | 13.75 ms at 123 s (after a 20% climb) | 363 | 8,817 |
| GT 745M 2048, 360 s | v6 | triangle: same best (8 corners, all ~347.8 ms) | 145.7 ms; budget ran out at re-spiral 3 | 190 | 115.2 |
| | v5 | tile scaling: new best | 128.0 ms | 211 | **130.4** |
| GT 745M 2048, 720 s | v6 | triangle: same best (6 corners built, best 593.6 ms) | 145.7 ms, no gain from the 2 shells off the corners; then tile scaling (re-spiral 4) → 126.3 ms | 526 | 131.9 |
| | v5 | tile scaling: new best | 127.9 → 126.2 ms | 540 | **132.2** |
| P2000 4096, 720 s | v6 | triangle: same best (15 corners, best 187.7 ms vs 98.8) | 97.6 ms after tile scaling at re-spiral 4; climbs 5-13 found nothing | 492 | 1,214.8 |
| | v5 | tile scaling: new best (97.6 ms) | 94.6 ms, then 84.9 → 82.7 ms (scaling after the 40% climb) | 632 | **1,310.8** |

**What the triangle did:**
- **On the 4060 Ti it works as a springboard, not as a landing spot.** The corners were never faster than the best kernel. But the four shells that spiraled up from them went 20.2 → 16.9 → 16.2 → 13.8 ms. Both v6 runs took the same path, to within a few µs, and reached the 13.8 ms valley by 78 s. v5 got there in one of two runs, and only at 123 s.
  - Over two runs each, v6 averaged 9,013 GFLOPS and v5 8,323 (+8%).
  - 9,062 is the highest SUNBEAM result on this card so far; the earlier best was 8,867.
- **This test was weaker than it looks.** On the 4060 Ti, re-spirals 1–2 never moved the best, so P1 and P2 were the same point and P1 fell back to the raw kernel. The triangle's base ran from the raw kernel to tinygrad's heuristic, 7 log2 steps long.
- **On the GT 745M at 360 s, the triangle was real but had no room.** P1 and P2 were different (thread tiles grew 8→32 and 16→32, |d| 2.24 log2). The budget ran out right after the corners were timed, so nothing spiraled up from them. v6 also gave up the tile-scaling step that made v5's gain, and came out 12% behind. - **On the GT 745M at 720 s, the springboard didn't happen.** P1 and P2 were 3 log2 apart (thread tile on axis 0 went 8 → 64). The corners ran 4× slower than the best (593.6 ms against 145.7), and the two shells that spiraled up from them found nothing. Once tile scaling ran a re-spiral later, v6 followed v5's path to the same valley (126.3 against 126.2 ms). The result is a tie, 131.9 against 132.2 GFLOPS (−0.2%), and the triangle cost one re-spiral's worth of time.
- **So far, then:** the triangle helped where the spirals had stalled (the 4060 Ti, where P1 = P2) and did nothing where the spirals had already moved the best (the GT 745M). The P2000 720 s run fits the same pattern: the spirals moved the best (P1 to P2 is 4 log2), the corners were twice as slow as the best, and v6 came out 7% behind v5 (1,214.8 against 1,310.8, which is v5's best P2000 result so far). **But see §6.3:** a single P2000 run swings about 7% on its own, so this one gap does not show the triangle cost anything there.

### 6.1 Why the GT 745M's corners were 4× slower: the register ceiling

The GT 745M is a GK107 (compute 3.0), which allows at most **63 registers per thread** and 1,024 threads per block. P1 and P2 differed on one axis only (thread tile 8 → 64), so the corners sat 2.6 log2 (about 6×) out along each of the other four tile directions:

| Corner | Accumulators per thread | Threads per block | What happens |
|---|---|---|---|
| register tile +, axis 0 or 1 | **128** | 256 | over 63 registers: spills to slow local memory |
| thread tile +, axis 1 | 16 | **2,048** | over the launch limit, never runs |
| thread tile −, axis 1 | 16 | 32 | blocks too small to fill the GPU |
| register tile −, axis 0 or 1 | 4 | 256 | too little reuse per load |

Every corner crossed a hardware limit along the one direction it moved. The equilateral height grows with |P2 − P1|, so the further the spirals had already moved, the further the corners overshoot.

### 6.2 v7, v8, v9: when to jump and when to stay close

- **v7:** the triangle only when the spirals stalled (P1 = P2); otherwise v5's tile scaling.
- **v8, the hex ring (Dan's "hex cube"):** each move doubles one tile size and halves another in the same family, so the product stays fixed: the same accumulators per thread, the same threads per block. With three axes those six moves are the hexagon you see looking down a cube's diagonal. `cube` mode adds the hexagon's 9 diagonals (6 short, plus 3 long ones that extend toward the faster corner) under an accumulator cap; `comb` mode uses two rings of the honeycomb (6, then 12) around the best two kernels.
- **v9:** the triangle when the spirals stall, the hex cube when they moved the best; tile scaling from re-spiral 4.

| Card, budget | Run | Re-spiral 3 | Matmul GFLOPS |
|---|---|---|---|
| 4060 Ti 4096, 120 s | v7 ×2 | triangle (stall) | 9,054 / 9,050 |
| | v8 comb ×2 | honeycomb, 26 and 55 cells, same best | 7,819 / 7,808 |
| | v9 ×2 | triangle (stall) | 8,953 / 8,927 |
| GT 745M 2048, 720 s | v7 | tile scaling (moved) | 132.1 |
| | v8 cube | 0 cells built (see §6.4) | 132.3 |
| | v9 | hex cube (moved): 18 cells built, same best | 131.8 |
| P2000 4096, 720 s | v7 | tile scaling (moved) | 1,225.2 |
| | v8 cube | 0 cells built (see §6.4) | 1,295.2 |
| | v9 | hex cube (moved): 23 cells built, **new best** (8×8 register tile, 98.3 ms) | 1,261.8 |

- **When the spirals moved the best, the hex cube is the cheap local check.** On the P2000 it found a new best at re-spiral 3: an 8×8 register tile (64 accumulators), the same per-thread tile as Anakin's hand-written sm_61 SGEMM. The final 1,261.8 is still inside the P2000's ±7% band (§6.3), so it is not a measured gain yet. On the GT 745M it tied.
- **On a stall, a far jump wins.** The honeycomb stays within 1–2 steps of the best and lost 14% on the 4060 Ti; the triangle's 7-step jump from the raw kernel is what found the faster valley.

### 6.3 Run-to-run variation on the P2000

v7 took the same branch as v5 on the same card and scored 1,225.2 against v5's 1,310.8. Same logic, about 7% apart, so one run per version on the P2000 cannot separate v5, v6 and v7. The 4060 Ti is steadier: four v6/v7 runs landed within 1% (8,964–9,062), while v5's two runs spread 7,830–8,817.

### 6.4 A bug in v8's first runs

On the P2000 and the GT 745M, v8 cube built no cells, so those two rows are v5 runs that spent one re-spiral on nothing. On the P2000, the cap of 32 accumulators (set for Kepler's 63 registers) rejected cells around a best that already used 64; Pascal allows 255 registers per thread. The cap is now never stricter than the centre kernel's own count, and the log counts every dropped cell by reason (over the cap, could not be built, already timed). The v9 runs carry that log: on the GT 745M all 18 cells were built (0 over the cap, 0 unbuildable; the 18 "already timed" are each cell's second build variant, identical when the best kernel has no extra options). On the P2000, 23 variants were built, 10 could not be built and 1 was already timed. The v8 runs had no counters, so why the GT 745M's v8 built none is not known.

## 🛠️ 7. Run it yourself

```sh
# inside the mu-tiny 0.2.2 image, or any tinygrad c7e0307261 checkout with tg/sunbeam.py on the path
BEAM=2 SUNBEAM_V=5 SUNBEAM_SEC=360 \
SUNBEAM_PEAK_GFLOPS=<card fp32 peak> SUNBEAM_PEAK_GBS=<card bandwidth> \
python3 your_script.py          # import sunbeam before tinygrad schedules anything
```

| Variable | Default | Meaning |
|---|---|---|
| `SUNBEAM` | 1 | 0 turns the patch off (plain BEAM) |
| `SUNBEAM_V` | 3 | 5 = this paper; 6 = triangle pivot, 7 = triangle on stall only, 8 = hex ring (`SUNBEAM_HEX=cube` or `comb`), 9 = triangle on stall + hex cube when moved (§6, lab copy only) |
| `SUNBEAM_SEC` | 360 | search budget **per kernel** |
| `SUNBEAM_PEAK_GFLOPS` / `_GBS` | off | card peaks for the physics guard; set them |
| `SUNBEAM_GUARD` | 1.25 | how far over peak counts as impossible |
| `SUNBEAM_MAX_THREADS` | 1024 | launch guard |
| `SUNBEAM_TINY_US` | 2000 | kernels faster than this stop on a stall instead of re-spiraling |

Peaks we used: 4060 Ti 23,500 GFLOPS / 288 GB/s; P2000 3,600 / 150; GT 745M 750 / 64.

Raw results: [`docs/results/v0.2.2.md`](../results/v0.2.2.md).
