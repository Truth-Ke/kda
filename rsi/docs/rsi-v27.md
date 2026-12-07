# RSI v27: per-shape promotion floor

## Scope

Replace the v24 portfolio rule (`tie_pct=3.0`, `lambda=2`, a 0.34
broken-fraction cap and a weighted-average sign gate) with one simple rule:

- every measured shape must keep `paired_delta_pct >= -0.5`;
- at least one shape must be `paired_delta_pct > max(0.5, aa_measured_pct)`;
- every shape must keep `aa_measured_pct <= 1.0`;
- correctness, same-process/same-binary timing and the existing hash/clock/
  device evidence stay mandatory.

The rule is `per_shape_floor/1`. It is opt-in; v13-v24 packages keep the
legacy rule and their evidence stays as recorded.

## Why

v24 exposed the gap:

- `tie_pct=3.0` records a -2.9% shape as a tie, so flashattn `main` -0.669%,
  flashattn `short` -1.871% and vllm `fp32` -1.128% all report
  `regressions: 0`.
- `broken_fraction_max=0.34` can never fire while `score = wins - 2*regressions
  > 0`; a single arbitrarily large guard regression can still promote.
- `held_out_768` has weight 0, so it is measured but never gates.
- the A/A ceiling is 3.0%, six times the 0.5% regression budget; a 2.575%
  benchmark passes.
- the candidate pair is frozen before exploration, so a better `run_003`
  cannot be promoted.

The research-backed designs (paired CI, target/guard/held-out roles, Holm,
MDE) were rejected as over-defence: at n=8 and a 0.5% margin they create false
inconclusive on fallback shapes. The point-estimate rule is the simplest gate
that still rejects the real -1.8% / -1.1% regressions.

## Validation

Replay of 25 historical duels (131 shapes, n=8):

- v22 7/9, v23 6/8, v24 6/8 pass.
- The rejects are the real regressions: flashattn `short` -1.87%, vllm `fp32`
  -1.13%, v22/v23 -1.29%/-1.08%.
- Residual risk: a true -0.7% regression whose point estimate is -0.31% can
  pass; v22 tileops `main` is such a case. The mitigation is optional (more
  groups or a confirmation run for a near-floor shape), not a gate.

## Implementation

- `scripts/duel_evidence.py`: `per_shape_floor/1` branch; legacy branches are
  untouched.
- `scripts/task_package.py`: validate the new promotion fields; legacy
  packages keep their fields.
- `rsi/campaign.py`: a campaign policy with `rule: per_shape_floor/1` needs
  only `aa_estimator`; legacy policy keys remain for old manifests.
- `rsi/run_campaign.py` and `rsi/kda_rsi.py` call the same `check_duel`, so the
  new rule is wired without a second checker.
- Campaign freeze records the checkout dirty state instead of refusing it.

## Workflow changes

- Exploratory `run_dev*` code and profiling may precede `docs/draft.md`;
  draft and plan are required before the first formal candidate benchmark.
- Formal run ids are any unique `run_*` id; `run_dev*` is the only special
  prefix (it marks non-formal evidence).
- Templates are optional references; a novel design is valid.
- Campaign freeze records the checkout dirty state instead of refusing it.
  Comparability still binds through the tool hashes, run-scoped source/binary
  hashes and the same-binary duel; dirty is provenance, not a gate.

## Deferred

True hidden held-out (current held-out is visible; the existing test package
is the unseen check), per-key dispatch records, autotune config freezing,
`n=16` for high-variance guards, and the per-package evaluator rewrite.

## Evidence

- cuDNN execution plans and Triton autotune keys: per-shape dispatch is normal.
- KernelBench `fast_p` / `fast_p@k`: aggregate and best-of-k hide regressions.
- MLPerf rules: shape-derived choices allowed; benchmark detection forbidden.
- Hoefler & Belli: run-to-run variance needs paired blocks and reported CIs.

The full research report and the four audits live in the session transcript;
this file is the durable decision record.
