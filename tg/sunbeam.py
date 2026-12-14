"""SUNBEAM v0: shell-spiral, multi-origin kernel search for tinygrad (Dan 2026-12-12). Earmark: docs/ideas/SUNBEAM_EARMARK_2026-12-12.md

Drop-in for tinygrad.codegen.opt.search.beam_search (tinygrad c7e0307261), patched at import; tinygrad itself is not forked.
Differences from BEAM, which starts at one kernel and keeps the k fastest children each step:
  1. Seeds from many origins at once: the default kernel (the core) plus golden-angle walks outward from it. Seed j walks
     F(j) steps (Fibonacci lengths 1,2,3,5,8,13...), choosing each step's action by a golden-ratio low-discrepancy sequence,
     so seeds land spread out in the action space instead of clumping near the core.
  2. Shells: shell r keeps the F(r+1) fastest (1,2,3,5,8 ... capped at BEAM's k), so the beam widens like a spiral.
  3. Self-similar growth: the best kernels also try re-applying their own last opt (the same tile split, one size up).
  4. Spike guard: tinygrad's own upcast/local/uop limits (get_kernel_actions, _try_compile) throw out cliff configs.
Score is measured time on the card, as BEAM. v1 (Dan 12/12 "do my spirals for the full duration ... let the math find the path"):
  - two cores: the raw kernel and tinygrad's hand-coded heuristic (what runs when BEAM is off), plus known-good seeds
    (CUTLASS-style local 8/16 x upcast 4 tiles on the two output axes), plus golden walks from both cores;
  - no early stop: when 2 shells pass with no gain, the spiral re-centres on the best kernel and launches fresh golden walks
    (Fibonacci lengths, new golden directions), so it runs until SUNBEAM_SEC (default 360 s, BEAM=8's matmul time);
  - only tiny kernels (best < SUNBEAM_TINY_US, default 2000 us) stop on stall, so helper kernels don't eat the budget.
  - physics guard (12/12, after v1 picked zero-writing kernels on the P2000 and "measured" 21,287 GFLOPS on a ~3 TFLOPS card):
    a candidate whose time implies more than SUNBEAM_PEAK_GFLOPS or SUNBEAM_PEAK_GBS x SUNBEAM_GUARD (default 1.25, Dan's
    "a LITTLE wiggle room ... i want to bend spacetime") is dropped; between 1.0x and the guard it is kept but logged as a
    "spacetime bend?" suspect for the harness to verify.
v2 (12/13): each re-spiral rotates the golden starting angle (no re-walking the same directions) and walks from the top 3
  kernels, not only the best.
v3 (12/13, Dan's phyllotaxis): re-spiral 2 was the breakthrough on the 4060 Ti and 3-16 found nothing, so a stall now changes
  the shape of the next re-spiral instead of repeating it (SUNBEAM_V=2 keeps the v2 re-spiral):
  - buckling (Shipman & Newell, plant tips): each dry re-spiral grows the family pair 5/8 -> 8/13 -> 13/21, while the pair's
    total stays within SUNBEAM_ARMS_MAX (default 34; v3.1 fix, v3 let the total reach 55); a breakthrough relaxes it to 5/8;
  - counter-winding families (pinecones, sunflowers): the arms split into a +golden family and a -golden family in
    consecutive-Fibonacci counts (5/8, 8/13, 13/21); the family that found the last gain gets the larger count; on a dry
    round the lead goes to the family with the larger share of its arms in the round's fastest third (v3.1 fix: v3 only
    swapped the lead every dry round), so the weaker family atrophies (success vs atrophy);
  - scale (helix, hurricane bands, galaxy arms): each family has narrow arms (short walks from the best, the tight start of a
    new spiral) and wide arms (long walks from the newest frontier, the far edge of the last wave); the reach grows with each
    dry re-spiral and snaps back to narrow on a gain.
v4 (12/13, Dan "go upwards not downwards ... based on opposition indicators of success", SUNBEAM_V=4): on a stall the spiral
  climbs instead of tightening. Opposition indicators = the (op, axis) pairs the top kernels share; a kernel or action scores by
  how little it uses them. Each dry re-spiral:
  - climbs: picks up to 3 centres that are slower than the best by at most the climb height (5%, then 10%, 20%, 40% as the dry
    count grows, SUNBEAM_CLIMB) and share the fewest opts with the winners;
  - walks from them with the opposite moves first: actions on (op, axis) pairs the winners rarely use, golden-indexed;
  - descends: the next shell expands the climb's N fastest results (N = number of centres), even if they rank below the frontier,
    so the spiral comes back down from the new height. A gain resets the climb to 5%.
v5 (12/13, SUNBEAM_V=5): every winner on the 4060 Ti (v1-v4) was tinygrad's heuristic recipe (4x4 register block, the reg4
  idea) plus "double the tile" moves found at re-spiral 2, and re-spirals 3+ were dry. So re-spirals 1-2 run as v3.1, then:
  - tile scaling on the best recipe: each split factor x2 and /2, and 2x2x2x2 redistribution (move one factor of 2 from
    one split to another, so the tile volume stays the same but its shape changes: 16x8 -> 8x16, 4x4 -> 8x2 ...);
  - equivalence: recipes are compared by the kernel shape they produce (full shape + axis types), so a split of 16 and
    two splits of 4 that give the same kernel are timed once, and the check runs before compile, not after;
  - when a scaling round finds nothing for the current best: opposite start + random shift, i.e. v4's opposition climb
    with a seeded random turn and random walk lengths, so it leaves the golden lattice; the next shell descends from it.
  The heuristic's own settings are printed at the start of every search ("SUNBEAM heuristic: ...").
Launch guard (12/13, Dan "go guard"): sbcheck found 13 of 135 v5 picks that stack a LOCAL split past 1,024 threads per block
  (8 x 16 x 16 = 2,048 on Pascal). tinygrad's get_kernel_actions drops those (BEAM_LOCAL_MAX 1024, BEAM_UPCAST_MAX 256), but
  SUNBEAM's own moves call apply_opt directly (self-similar repeat, tile scaling x2, known seeds, the cache replay), and the
  CUDA launch status is never read during timing, so a kernel that never launched timed as fast and left its output as it was.
  Every candidate now passes tinygrad's own upcast/local limits before compile, and the compiled launch block (local_size)
  must fit the renderer's per-axis local_max and SUNBEAM_MAX_THREADS (default 1024) before it is timed. A cached recipe that
  fails the guard is searched again. Counts print in "SUNBEAM done: ... N over the launch limit".
Use: import sunbeam before tinygrad schedules anything, run with BEAM=<k>. SUNBEAM=0 turns the patch off.
"""
import math, time
import tinygrad.codegen.opt.search as S
from tinygrad.helpers import getenv, flatten, CACHELEVEL, diskcache_get, diskcache_put, IGNORE_BEAM_CACHE
from tinygrad.uop.ops import sym_infer, UOp, Ops
from tinygrad.device import Device
from tinygrad.dtype import AddrSpace, dtypes

PHI = (1 + 5 ** 0.5) / 2
def fib(n:int) -> int:  # 1, 2, 3, 5, 8, 13 ... for n = 1, 2, 3 ...
  a, b = 1, 2
  for _ in range(n - 1): a, b = b, a + b
  return a

class _Timer:
  """tinygrad's beam_search inner loop: compile in the worker pool, drop duplicates and 1000x-compute outliers, time on device."""
  def __init__(self, s, allow_test_size):
    self.var_vals = {p.expr: int(p.vmax + p.vmin) // 2 for p in s.ast.variables()}
    params = {p.arg.slot: p for p in s.ast.backward_slice if p.op is Ops.PARAM and p.arg.slot >= 0}
    self.args = [UOp.const(0, dtypes.int)] * (max(params, default=-1) + 1)
    for i, p in params.items():
      self.args[i] = UOp.const(self.var_vals[p.expr], p.dtype) if p.addrspace is AddrSpace.ALU else UOp.new_buffer(s.ren.target.device, p.max_numel(), p.dtype)
    self.dev, self.pool, self.seen, self.ats = Device[s.ren.target.device], S.get_worker_pool(), set(), allow_test_size
    self.best, self.least_ops, self.timed_n, self.rejected, self.over_launch, self.ren = math.inf, math.inf, 0, 0, 0, s.ren
    self.pf, self.pb, self.guard, self.bends = getenv("SUNBEAM_PEAK_GFLOPS", 0.0) * 1e9, getenv("SUNBEAM_PEAK_GBS", 0.0) * 1e9, getenv("SUNBEAM_GUARD", 1.25), 0
  def time(self, cands:list) -> list:
    out, n0 = [], len(cands)
    cands = [k for k in cands if _limits_ok(k)]; self.over_launch += n0 - len(cands)  # launch guard, before compile
    for i, proc in ((map if self.pool is None else self.pool.imap_unordered)(S._try_compile, enumerate(cands))):
      if proc is None: continue
      prg, _ = proc
      if (lib := prg.src[3].arg) in self.seen: continue
      if not _launch_ok(prg, self.ren, self.var_vals): self.over_launch += 1; self.seen.add(lib); continue  # launch guard, compiled
      est = prg.src[0].arg.estimates
      self.least_ops = min(ops := sym_infer(est.ops if est is not None else 0, self.var_vals), self.least_ops)
      if self.least_ops * 1000 < ops: continue
      self.seen.add(lib)
      try: tms = S._time_program(prg, self.var_vals, self.args, early_stop=self.best * 3 if self.best < math.inf else 1.0,
                                 allow_test_size=self.ats, clear_l2=hasattr(self.dev, 'invalidate_caches'), dev_timeout=getenv("BEAM_DEV_TIMEOUT", 1))
      except RuntimeError: continue
      tm = min(tms)
      mem = sym_infer(est.mem if est is not None else 0, self.var_vals)
      over = max(ops / tm / self.pf if self.pf and tm > 0 else 0, mem / tm / self.pb if self.pb and tm > 0 else 0)
      if over > self.guard: self.rejected += 1; continue  # faster than the card can physically go: a kernel that skips its work
      if over > 1.0:
        self.bends += 1; print(f"SUNBEAM spacetime bend? {over:.2f}x peak, opts {cands[i].applied_opts}", flush=True)
      out.append((cands[i], tm)); self.timed_n += 1
      self.best = min(self.best, out[-1][1])
    return sorted(out, key=lambda x: x[1])

def _limits_ok(k) -> bool:
  """tinygrad's get_kernel_actions rule (BEAM_UPCAST_MAX, BEAM_LOCAL_MAX), applied to every SUNBEAM candidate before compile."""
  from tinygrad.helpers import prod
  up, lcl = 1, 1
  tc_up = next((prod(u.arg[0]) // u.arg[2] for u in k.ast.backward_slice if u.op is Ops.WMMA), 1)
  for x, t in zip(k.full_shape, k.axis_types):
    if t is S.AxisType.UPCAST: up *= x
    elif t in (S.AxisType.WARP, S.AxisType.LOCAL): lcl *= x
  try: return up // tc_up <= getenv("BEAM_UPCAST_MAX", 256) and lcl <= min(getenv("BEAM_LOCAL_MAX", 1024), getenv("SUNBEAM_MAX_THREADS", 1024))
  except TypeError: return True  # symbolic shape: leave it to the launch check

def _launch_ok(prg, ren, var_vals) -> bool:
  """The compiled launch block: each axis within the renderer's local_max, threads per block within SUNBEAM_MAX_THREADS."""
  try: ls = [int(sym_infer(x, var_vals)) for x in prg.arg.local_size]
  except Exception: return True
  lmax = getattr(ren, "local_max", None) or ()
  if any(m and v > m for v, m in zip(ls, lmax)): return False
  n = 1
  for v in ls: n *= v
  return n <= getenv("SUNBEAM_MAX_THREADS", 1024)

def _walk(s, j:int, steps:int, turn:float=0.0, wind:int=1):
  cur = s
  for t in range(steps):
    acts = list(S.get_kernel_actions(cur, include_0=False).values())
    if not acts: break
    # golden-ratio rotation per seed, step, re-spiral; wind=-1 turns the other way (the counter-winding family)
    cur = acts[int((turn + wind * ((j + 1) * PHI + t * PHI * PHI)) % 1.0 * len(acts))]
  return cur

def _fmt(opts) -> str:
  out = []
  for o in opts:
    a = o.arg
    out.append(f"{o.op.name}@{o.axis}=" + (f"{a[0]}x{a[1].name}" if isinstance(a, tuple) and len(a) == 2 and hasattr(a[1], "name") else f"{a}"))
  return " ".join(out) or "(none)"

def _shape_key(k):
  """2x2x2x2 equivalence: two recipes that end in the same kernel shape and axis types are the same kernel."""
  try: return (tuple(str(x) for x in k.full_shape), tuple(str(x) for x in k.axis_types))
  except Exception: return tuple(k.applied_opts)

def _rebuild(s, opts):
  k = s.copy()
  for o in opts: k.apply_opt(o)
  return k

def _scale(s, best) -> list:
  """v5 tile scaling: each split factor x2 and /2, plus moving one factor of 2 between two splits (volume kept)."""
  rec, out = list(best.applied_opts), []
  sp = [i for i, o in enumerate(rec) if isinstance(o.arg, tuple) and len(o.arg) == 2 and isinstance(o.arg[0], int) and o.arg[0] >= 2]
  def amt(o, f): return S.Opt(o.op, o.axis, (int(o.arg[0] * f), o.arg[1]))
  variants = []
  for i in sp:
    variants.append({i: 2})
    if rec[i].arg[0] >= 4: variants.append({i: 0.5})
  for i in sp:
    if rec[i].arg[0] < 4: continue
    for j in sp:
      if j != i: variants.append({i: 0.5, j: 2})  # 2x2x2x2: same volume, new shape
  for v in variants:
    try: out.append(_rebuild(s, [amt(o, v[n]) if n in v else o for n, o in enumerate(rec)]))
    except Exception: pass
  return out

def _sig(k) -> set: return {(o.op, o.axis) for o in k.applied_opts}

class _Climb:
  """v4: opposition-guided climb out of a stall (see module docstring)."""
  def __init__(self): self.dry, self.base = 0, getenv("SUNBEAM_CLIMB", 0.05)
  def plan(self, best, frontier, gj:int, turn:float, nw:int, rng=None):
    from collections import Counter
    win = Counter(p for x in frontier[:8] for p in _sig(x[0]))  # what success looks like right now
    h = self.base * (2 ** min(self.dry, 3))
    hill = [x for x in frontier[1:] if x[1] <= best[1] * (1 + h)]
    centres = [x[0] for x in sorted(hill, key=lambda x: (sum(win[p] for p in _sig(x[0])), x[1]))[:3]] or [best[0]]
    out = []
    for c in centres:
      for a in range(max(nw // len(centres), 4)):
        cur, j = c, gj + a
        for t in range(fib(rng.randint(1, 5) if rng else a % 5 + 1)):
          acts = list(S.get_kernel_actions(cur, include_0=False).values())
          if not acts: break
          acts.sort(key=lambda k: sum(win[p] for p in _sig(k) - _sig(cur)))  # opposite moves first
          half = acts[:max(len(acts) // 2, 1)]
          cur = half[int((turn + (j + 1) * PHI + t * PHI * PHI) % 1.0 * len(half))]
        out.append(cur)
    return out, h, len(centres)

class _Phyllo:
  """v3 re-spiral shape: buckling arm counts, two counter-winding families, narrow/wide scale (see module docstring)."""
  def __init__(self):
    self.arms, self.prev, self.dry, self.lead, self.amax, self.score = 8, 5, 0, 1, getenv("SUNBEAM_ARMS_MAX", 34), {1: 0, -1: 0}
  def plan(self, best, frontier, gj:int, turn:float):
    big, small = self.arms, self.prev  # consecutive Fibonacci pair, e.g. 8/13 -> the leading family gets 13
    fam = {self.lead: max(big, small), -self.lead: min(big, small)}
    reach = min(2 + self.dry, 7)  # walk length index: fib(2)=2 narrow ... fib(7)=21 wide
    tips = [x[0] for x in frontier[:max(3, self.dry + 1)]] or [best]
    out = []
    for wind, n in fam.items():
      for a in range(n):
        j = gj + a
        if a % 2 == 0: out.append((wind, _walk(best, j, fib(1 + a // 2 % 3), turn, wind)))  # narrow: 1-3 steps from the best
        else: out.append((wind, _walk(tips[a // 2 % len(tips)], j, fib(reach - (a // 2) % 2), turn, wind)))  # wide: far edge
    return out, sum(fam.values()), fam
  def result(self, gained:bool, winner_wind, new:list, winds:dict, sizes:dict):
    # atrophy (v3.1): score each family by the share of its arms that landed in this round's fastest third, so the lead goes
    # to whichever family is closer to success even when neither beat the best; a tie keeps the current lead
    top = new[:max(len(new) // 3, 1)]
    self.score = {w: sum(1 for k, _ in top if winds.get(id(k)) == w) / max(sizes.get(w, 1), 1) for w in (1, -1)}
    if gained:
      self.arms, self.prev, self.dry = 8, 5, 0
      if winner_wind is not None: self.lead = winner_wind
      return
    self.dry += 1
    # buckle (v3.1): the next pair is (big, small+big); grow only while the pair's TOTAL arms stays within SUNBEAM_ARMS_MAX,
    # so 5/8 (13) -> 8/13 (21) -> 13/21 (34) and it holds there at the default 34
    if self.arms + (self.arms + self.prev) <= self.amax: self.arms, self.prev = self.arms + self.prev, self.arms
    if self.score[-self.lead] > self.score[self.lead]: self.lead = -self.lead  # the weaker family atrophies

def _known(s) -> list:
  """CUTLASS-style starts: LOCAL a x b threads, then UPCAST c x d per thread, on output axes 0 and 1. Invalid ones are skipped."""
  out = []
  for la, lb, ua, ub in [(16,16,4,4), (8,16,4,4), (16,8,4,4), (8,8,4,4), (16,16,4,2), (32,8,4,4)]:
    k = s.copy()
    try:
      for o in [S.Opt(S.OptOps.SPLIT, 0, (la, S.AxisType.LOCAL)), S.Opt(S.OptOps.SPLIT, 1, (lb, S.AxisType.LOCAL)),
                S.Opt(S.OptOps.SPLIT, 0, (ua, S.AxisType.UPCAST)), S.Opt(S.OptOps.SPLIT, 1, (ub, S.AxisType.UPCAST))]: k.apply_opt(o)
      out.append(k)
    except Exception: pass
  return out

def sunbeam(s, amt:int, allow_test_size=True):
  key = {"ast": s.ast.key, "amt": f"sunbeam{amt}", "allow_test_size": allow_test_size, "device": s.ren.target.device, "suffix": s.ren.suffix}
  if not IGNORE_BEAM_CACHE and CACHELEVEL >= 1 and (val := diskcache_get("beam_search", key)) is not None:
    ret = s.copy()
    for o in val[len(s.applied_opts):]: ret.apply_opt(o)
    if _limits_ok(ret): return ret
    print(f"SUNBEAM cached recipe over the launch limit, searching again: {_fmt(ret.applied_opts)}", flush=True)
  st, budget, min_prog, log = time.perf_counter(), getenv("SUNBEAM_SEC", 360), getenv("BEAM_MIN_PROGRESS", 0.01) / 1e6, getenv("SUNBEAM_LOG", 1)
  T = _Timer(s, allow_test_size)
  from tinygrad.codegen.opt.heuristic import hand_coded_optimizations
  try: hc = hand_coded_optimizations(s.copy())
  except Exception: hc = s
  nw, gj = getenv("SUNBEAM_SEEDS", 12), 0
  if log: print(f"SUNBEAM heuristic: {_fmt(hc.applied_opts)}", flush=True)
  seeds = [s, hc] + _known(s) + [_walk(c, j, fib(j % 6 + 1)) for j in range(nw) for c in (s, hc)]
  gj = nw
  frontier = T.time(seeds)
  if not frontier: return S._orig_beam_search(s, amt, allow_test_size)
  best, stall, r, expanded = frontier[0], 0, 1, set()
  respirals, tiny_us, ver, ph, cl, forced = 0, getenv("SUNBEAM_TINY_US", 2000), getenv("SUNBEAM_V", 3), _Phyllo(), _Climb(), []
  import random; rng, scaled_for, keys = random.Random(getenv("SEED", 0) * 7919 + 1), None, set()
  if log: print(f"SUNBEAM shell 0: {len(seeds)} seeds -> {len(frontier)} timed, best {best[1]*1e6:.0f} us", flush=True)
  while time.perf_counter() - st < budget:
    k = min(fib(r), max(amt, 1))
    keep = [x for x in frontier if tuple(x[0].applied_opts) not in expanded][:k]
    keep += [x for x in forced if tuple(x[0].applied_opts) not in expanded and x not in keep]; forced = []  # v4: descend from the climb
    if not keep: stall = 2
    for si, _ in keep: expanded.add(tuple(si.applied_opts))
    cands = flatten([S.get_kernel_actions(si, include_0=False).values() for si, _ in keep]) if keep else []
    for si, _ in keep[:2]:  # self-similar: same opt again, one size up
      if si.applied_opts:
        try: s2 = si.copy(); s2.apply_opt(si.applied_opts[-1]); cands.append(s2)
        except Exception: pass
    timed = T.time(cands)
    frontier = sorted(timed + [x for x in frontier if tuple(x[0].applied_opts) not in expanded], key=lambda x: x[1])
    if timed and timed[0][1] < best[1] - min_prog: best, stall = timed[0], 0
    else: stall += 1
    if log: print(f"SUNBEAM shell {r}: width {k}, {len(cands)} cands, {len(timed)} new timed, best {best[1]*1e6:.0f} us, "
                  f"{time.perf_counter()-st:.0f} s", flush=True)
    if stall >= 2:
      if best[1] * 1e6 < tiny_us: break  # helper kernel: not worth the budget
      # re-spiral: re-centre on the best and launch fresh golden walks (new directions, Fibonacci lengths)
      respirals += 1; turn = (respirals * PHI) % 1.0  # rotate the starting angle every re-spiral
      shape = ""
      if ver >= 5 and respirals >= 3:
        if scaled_for != tuple(best[0].applied_opts):  # tile scaling, once per new best
          scaled_for = tuple(best[0].applied_opts)
          cands = []
          for k in _scale(s, best[0]):
            if (kk := _shape_key(k)) not in keys: keys.add(kk); cands.append(k)
          new = T.time(cands)
          shape = f", tile scaling: {len(cands)} new shapes"
        else:  # opposite start + random shift
          walks, h, nc = cl.plan(best, frontier, gj, rng.random(), nw, rng); gj += len(walks)
          new = T.time(walks); forced = new[:nc]
          shape = f", opposite start + random shift: climb {h*100:.0f}% from {nc} centres"
        gained = bool(new) and new[0][1] < best[1] - min_prog
        cl.dry = 0 if gained else cl.dry + 1
        if gained: shape += f", gain: {_fmt(new[0][0].applied_opts)}"
      elif ver == 4:
        walks, h, nc = cl.plan(best, frontier, gj, turn, nw); gj += len(walks)
        new = T.time(walks)
        gained = bool(new) and new[0][1] < best[1] - min_prog
        forced = new[:nc]
        cl.dry = 0 if gained else cl.dry + 1
        shape = f", climb {h*100:.0f}% from {nc} opposite centres, dry {cl.dry}"
      elif ver >= 3:  # v3.1, and v5's re-spirals 1-2
        plan, n, fam = ph.plan(best[0], frontier, gj, turn); gj += n
        winds = {id(k): w for w, k in plan}
        new = T.time([k for _, k in plan])
        gained = bool(new) and new[0][1] < best[1] - min_prog
        ww = winds.get(id(new[0][0])) if new else None
        shape = f", arms {n} (+{sum(1 for w, _ in plan if w > 0)}/-{sum(1 for w, _ in plan if w < 0)}), dry {ph.dry}"
        ph.result(gained, ww, new, winds, fam)
        shape += f", top-third share +{ph.score[1]:.2f}/-{ph.score[-1]:.2f}, next lead {'+' if ph.lead > 0 else '-'}"
        if gained: shape += f", gain from the {'+' if ww and ww > 0 else '-'} family"
      else:
        tops = [x[0] for x in frontier[:3]] or [best[0]]  # walk from the top 3, not only the best
        walks = [_walk(c, j, fib((j - gj) % 6 + 1), turn) for c in tops for j in range(gj, gj + max(nw // len(tops), 4))]; gj += nw
        new = T.time(walks)
      frontier = sorted(new + frontier, key=lambda x: x[1])
      if new and new[0][1] < best[1] - min_prog: best = new[0]
      if log: print(f"SUNBEAM re-spiral {respirals}: {len(new)} new timed, best {best[1]*1e6:.0f} us{shape}, {time.perf_counter()-st:.0f} s", flush=True)
      stall = 0
      if not new and not [x for x in frontier if tuple(x[0].applied_opts) not in expanded]: break
    r += 1
  if CACHELEVEL >= 1: diskcache_put("beam_search", key, best[0].applied_opts)
  if log: print(f"SUNBEAM done: {T.timed_n} kernels timed, {T.rejected} rejected by the physics guard, {T.over_launch} over the launch limit, {T.bends} spacetime-bend suspects, best {best[1]*1e6:.0f} us, {time.perf_counter()-st:.0f} s, opts {best[0].applied_opts}", flush=True)
  return best[0]

if getenv("SUNBEAM", 1) and not hasattr(S, "_orig_beam_search"):
  S._orig_beam_search, S.beam_search = S.beam_search, sunbeam
