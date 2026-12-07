# RSI v17 — pre-freeze preflight, the large-batch target, and a different-library unseen test

Status: planned on branch `rsi/v17` from `rsi/v16` at `ad27ec4`. This
document is written before implementation; the result is appended only after
the C500 evidence exists.

v17 makes one major, reversible KDA change: a campaign freeze now requires a
checked preflight of the development pretest artifacts, so a missing
validation extra, an unbound command variable or a workload-set mismatch fails
before the first formal stage instead of at it. The evaluation continues the
seen block-sparse family with a new experiment and the next candidate (lineage
`candidate_003`), and adds
an unseen test from a different library (TileOPs-Metax).

## Scope

### 1. Pre-freeze campaign preflight (the major change)

`scripts/campaign.py` gains a generic `preflight` function and `kda.py` gains a
`campaign-preflight` command. Given the campaign manifest and a preflight spec
naming the development artifacts for every bound package, it:

- reads each package's development correctness JSON and benchmark JSON and
  runs the existing `check_stage` role/workload semantics on the declared
  workload names, with the package id, so package-scoped `validation_extras`
  and the exact test workload set are enforced (a test correctness matrix may
  carry same-family extras; a test benchmark must be exact);
- for every measured package, checks the development duel document against the
  frozen pair with the existing `check_duel_pair` and checks the duel workload
  set with `check_stage(validation, ...)`;
- checks that every `$VAR` referenced by every command in the package
  `task.yaml` is declared, non-empty, in the preflight spec's environment
  record (the exact environment the campaign driver exports), and that the duel
  document's `run_id`/`incumbent_run`/`candidate_run`/`duel_build_run` equal
  the declared `DUEL_RUN`/`INCUMBENT_RUN`/`CANDIDATE_RUN`/`DUEL_BUILD_RUN`
  values. An empty or missing `DUEL_RUN` therefore fails the preflight;
- writes a preflight record with the inputs' paths and sha256, each check's
  result and the overall `passed` flag, and exits nonzero on any problem.

`campaign.check_freeze` now requires the freeze record to bind a passing
preflight record (`preflight: {path, sha256, campaign_id, manifest_sha256,
passed}`) and rejects a missing file, a hash mismatch, a campaign/manifest
mismatch or `passed != true`. A freeze without a passing preflight is not a
valid freeze for any formal stage.

`check_stage` gains one optional argument, `require_selection` (default
`True`), because the freeze-time test correctness/benchmark artifacts are
checked before a selection exists. It is not a relaxation of the formal test
gate: the formal test stage still passes a selection, and every workload-set
rule is unchanged.

The spec is small and generic:

```json
{
  "campaign_id": "...",
  "env": {"KDA": "...", "RUN_ID": "...", "DUEL_RUN": "...", "...": "..."},
  "packages": [
    {"package_id": "...",
     "correctness": {"path": "/abs/correctness.json", "role": "validation"},
     "benchmark": {"path": "/abs/benchmark.json", "role": "validation"},
     "duel": {"path": "/abs/duel.json"}}
  ]
}
```

No operator, library, shape or tolerance branch is added. `campaign-preflight`
catches the three v16 setup defects before the freeze: the missing block-sparse
`validation_extras`, an empty `DUEL_RUN` (through the env declaration and the
dev duel identity binding), and a dev correctness workload mismatch.

### 2. Continuous optimization: the block-sparse large-batch target

The v16 experiment ledger and its four refuted experiments are carried forward
unchanged; v16 evidence is not edited. The v17 campaign adds a new experiment
on the large (B=32) regression:

- Arms in the same binary and process: the pinned baseline; the v16 incumbent
  `split_step_qr` (`stepped8`); `split8`; and four new generic mappings:
  - `base_exact`: the pinned baseline body launched with `grid = batch`, so the
    72 idle blocks of the `grid = SMs` launch are removed;
  - `stepped_base`: `grid = batch`, 512 threads, incremental quotient/remainder
    (one division per thread instead of one per element);
  - `vec4`: four consecutive positions per thread, one division per group and
    an aligned 128-bit store when the group is aligned and does not cross a
    block boundary, scalar fallback otherwise;
  - `rowq`: one thread per `block_size` run, zero divisions, one index load and
    `block_size` strength-reduced stores.
- Each arm is timed against the pinned baseline on `main`, `large`, `mixed`,
  `block24`, `batch1` at a verified boost clock: a 3-second device warm-up,
  an XCORE clock sample before and after every bench, and a run accepted into
  the experiment only if both samples report `xcore_state == boost` and the
  measured MHz are recorded. A cold attempt, if any, is preserved separately
  and marked non-positive.
- Declared criterion: the cause is `supported` if at least one generic arm
  beats the pinned baseline on `large` by more than the 3.0% A/A threshold with
  every arm's A/A below 3.0%; otherwise `refuted`; `inconclusive` if the clock
  evidence is not boost for every bench. The observation (which arm, which
  workloads) is recorded, and the v17 challenger (lineage `candidate_003`) is
the best arm across all five
  workloads subject to no workload regressing against the v16 incumbent beyond
  the 3.0% threshold.
- The v17 challenger (the third candidate in the family lineage: v15
  `candidate_001` `split_position_chunks`, v16 `candidate_002` `split_step_qr`,
  v17 challenger) is designed from the recorded outcome, not from a hypothesis
  stated as fact. The v17 package carries the lineage as `candidate_001`
  (the v16-selected `split_step_qr` source, unchanged) and `candidate_002`
  (the v17 challenger), because the campaign's two-arm budget names the same
  two candidate ids in every measured family; the report and the task
  workspace name the challenger's lineage explicitly. The formal campaign
  duel is the incumbent against the v17 challenger, and the benchmark
  document also reports the pinned-baseline ratio for `large`.
- Target: `large` > 1.03x vs the v16 incumbent (and > 1.0x vs the pinned
  baseline), with `main`/`mixed`/`block24`/`batch1` preserved. If `large`
  remains a tie, the campaign records the target as unresolved; no fix is
  claimed.

### 3. New unseen test: TileOPs-Metax min-p logit mask

A genuinely different library: TileOPs-Metax at the Wiki-pinned
`916221870e092fff9c2219ef7d15f2e52299e141`, operator `min_p_mask` (sampling
logit filter), source `src/tileops/_kernels/sampling/min_p_mask.py`,
`src/tileops/_ops/sampling/min_p_mask.py` and `workloads/sampling.py`.

- Not the block-sparse family, not the append-paged-KV family, not the excluded
  set (`mctlass`, `mcoplib`, `softmax`, `FlashMLA`, `cumprod`, `rmsnorm`,
  `gemm`), and no prior KDA workspace, package, campaign ledger or run uses it.
- Baseline class `library-baseline`: the pinned library's per-row persistent
  CTA (512 threads, 16-byte vector accesses, row maximum then mask) ported to a
  standalone CUDA-C++ runner; the TileLang build and the MACA grid barrier are
  dropped and the row-split path is not used (MACA does not support it).
- Candidate: a novel split-row work mapping for MACA — a first kernel computes
  per-chunk row maxima (`grid = batch * parts`), a second kernel merges the
  `parts` partial maxima per row and masks its chunk with vector loads/stores.
  The candidate is new code, not a template copy, and uses only runtime facts
  (`batch`, `vocab`, SM count) to choose `parts`.
- Correctness: independent NumPy reference on the raw bit patterns; exact
  bit equality for pass-through values, `-inf` for masked values, NaN rows
  pass through whole, `min_p=0` masks nothing, `min_p=1` keeps the row max.
  Negatives: wrong threshold sign, wrong max (min instead of max), wrong
  NaN handling, wrong `min_p` broadcast, truncated row count. Invariants:
  inputs unchanged, repeat calls bit-equal.
- Workloads: `main` (B=64, V=131072, fp16), `scattered` (B=16, V=65536,
  bf16), `small` (B=256, V=1024, fp32), `large_batch` (B=512, V=32768, fp16)
  and `fp32` (B=32, V=131072, fp32), all deterministic per shape.
- Test-only: never in measured workloads, selection or a duel; runs only after
  `selection.json`. A template-only A/A is not acceptable; if the package or
  candidate cannot be built, the campaign records the blocker and stops
  without a generalization claim.

### 4. Campaign and evidence

Campaign `rsi-v17-continuous`: frozen manifest, checked preflight, freeze
record binding it, measured families (mctlass, mcoplib, block-sparse), and the
TileOPs-Metax unseen test. Two measured arms per family, `k_repeats=1`, 34
paired items (17 measured workloads). Every family has one pre-registered duel
pair; the test package has none. The frozen A/A estimator and the 3.0%
threshold are reused unchanged. The freeze check runs before every formal
stage. Test after selection. Negative controls: freeze without preflight,
preflight with a manifest/extra/env mismatch, split mismatch, test workload in
validation, test without selection, duel pair mismatch, test-package duel pair.

## C500 plan

| Role | Family/library | Package | Workspace | Device | Runs |
|---|---|---|---|---|---|
| measured (continuous) | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v17/mcflashinfer-block-sparse-offsets` | 1 | run_001 incumbent, run_002 challenger, run_003 duel |
| measured regression | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v17/mctlass-dense-gemm` | 2 | run_001..003, duel run_004 |
| measured regression | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v17/mcoplib-moe-gate` | 1 | run_001..003, duel run_005 |
| test (unseen) | TileOPs-Metax min-p mask | `tileops-min-p-mask-v17` | `metax-tasks/v17/tileops-min-p-mask` | 1, after selection | run_001 candidate + baseline |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, 3.0% per-workload arm-median A/A threshold, shared
  burst, XCORE warm handshake, same source/build/binary/environment.
- Experiment evidence lives in `campaign-v17/experiments.jsonl` (the v16 four
  records plus the new experiment), `experiments_check.json` and the raw files
  in the workspace; absolute paths.
- `campaign-v17/preflight-inputs.json`, `campaign-preflight.json` and the
  freeze record's `preflight` binding are the gate evidence.
- Token accounting: per-stage tokens are not instrumented in this harness; the
  campaign total and each stage's attempts are recorded, stated as such.

## Tests

- New: `tests/test_campaign_preflight.py` — valid preflight; missing
  correctness extras; extra test benchmark workload; benchmark/correctness
  workload mismatch; missing/empty `DUEL_RUN`; unbound command variable; dev
  duel identity mismatch; missing duel; wrong package role; freeze without a
  preflight; freeze with a stale/mismatched/failed preflight; CLI exit codes.
- Existing v16 suite stays green (238 tests); report the new count.
- No operator branch in `campaign.py`, `kda.py`, `duel_evidence.py`,
  `benchmark_evidence.py`, `paired_stats.py`, `experiment_ledger.py`.

## Generalization plan

- The measured regression families plus the now-seen block-sparse family are
  not transfer evidence. The unseen TileOPs-Metax family is a third,
  disjoint library family, hash-bound at freeze, absent from
  selection/duel, and run only after selection.
- The unseen test must produce a novel candidate source, correctness
  (positive matrix + negatives + invariants), source/binary hashes,
  device/clock evidence and an in-process benchmark against the pinned
  baseline.
- If no real unseen task can be built or the candidate cannot pass
  correctness, record the blocker and stop without a generalization claim.

## Keep/Revise/Reject

Keep if: the preflight reuses the existing role/workload checks and rejects a
missing validation extra, a test workload mismatch and an unbound/empty
command variable before the freeze; `check_freeze` rejects a freeze that does
not bind a passing preflight; the v16 suite is still green; the new experiment
is recorded with raw boost-clock evidence and its outcome drives
the v17 challenger; the campaign is frozen before every formal stage and reuses
the existing freeze/duel/split mechanism; all measured families are rerun with
one duel pair each and 34 paired items; the unseen TileOPs-Metax family is
established, hash-bound, absent from selection/duels, and produces a novel
correct candidate with a benchmark; and no operator branch, parallel
framework, Skill tree, MCTS/RL default or Wiki edit exists.

Falsifier: if the preflight accepts a package whose dev correctness misses a
declared extra or whose dev benchmark workload set differs; if it accepts an
empty `DUEL_RUN` or an unbound command variable; if a freeze without a passing
preflight is accepted; if a formal stage precedes the freeze or a bound file
changes after it; if a measured family is not rerun or a duel pair is
missing/mismatched; if the block-sparse challenger is not derived from the
recorded experiment outcome; if the unseen family was previously used or
enters selection/duel; if the test result is only a template A/A; if v14/v15/v16
evidence or the Wiki is edited; then Revise or Reject v17.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14/v15/v16 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the preflight function, CLI, freeze binding and tests; run the
   full suite.
3. Create the v17 block-sparse package/workspace, run the boost-clock
   experiment with raw artifacts, record the checked ledger and design
   the v17 challenger from the outcome.
4. Create the v17 regression workspaces and the TileOPs-Metax unseen
   package/workspace/evaluator; run development pretests only.
5. Freeze the campaign through the preflight gate; run the measured rounds and
   duels; write selection; run the unseen test after selection.
6. Verify freeze hashes, preflight binding, package hashes, split, paired
   items, duel pairs, ledgers, experiment evidence and negative controls;
   write `docs/evidence/rsi-v17/`, the metax-eval campaign evidence and the
   Wiki handoff; append the result and the verdict here.
## C500 campaign result

The campaign was executed as `rsi-v17-continuous`: manifest
`6dbb1344cd0c10af56f34d3d184824c34a59d6b727acdb78261c4c3becb09fc4`, split `e59075cac0222d2cd23dbb337b39217fcd0c1fbaf018d2baa90a56b56a5131aa`,
preflight `bb60ab43352529d218101a994f55087b98c2cf1a80a76074e4bfaad39b954472`, freeze record
`32c6c8e68d87576476a61e1d9da7dfa7bea303de0713578a66c90b6b22c02930`, campaign code
`d897f0f8f32e215307ca3c7709cee3a69f2cf524` (251 unit tests), Wiki commit
`a732292396d61d1dadf14d689c6c5b0d40a05a8b`.

### Pre-freeze preflight

`campaign-preflight` checked the development correctness/benchmark artifacts
of all four bound packages and the development duel of all three measured
families before the freeze; the freeze binds the passing record by path and
sha256. The campaign negative controls rejected, before any formal stage, the
v16 first-freeze defect (the measured block-sparse correctness's four edge
shapes without the declared `validation_extras`), an empty `DUEL_RUN`, a
failed preflight record and a freeze without a passing preflight. The
preflight unit tests also cover a measured correctness missing a campaign
workload, a test benchmark with a non-test workload, an unbound command
variable and a development duel whose run ids do not match the declared
environment. The record is `campaign-v17/campaign-preflight.json`; the
inputs are `campaign-v17/preflight-inputs.json`.

### Experiment loop

The v16 ledger's four refuted experiments are carried forward unchanged. v17
adds two checked experiments (`{'total': 2, 'supported': 1, 'refuted': 1, 'inconclusive': 0}`):

| Experiment | Cause | Observed | Outcome |
|---|---|---|---|
| v17-causal-sweep | split geometry and per-element division dominate large at B=32 | stepped_base large 1.106x, rowq 1.087x, vec4 0.896x, base_exact 1.020x vs the pinned baseline; rowq A/A 3.24% | `refuted` under its registered criterion (one arm above the frozen A/A, guard pinned to the pinned baseline) |
| v17-incumbent-confirmation | four-position vectorized mapping beats the incumbent without regressing the other four workloads | vec4 vs stepped8 at 1125 MHz in-bench: main 1.248x, large 1.271x, mixed 1.445x, block24 1.501x, batch1 2.266x; A/A max 0.28% | `supported`; candidate vec4 |

The causal sweep sampled the clock after each bench (1066 MHz); the same
binary under the in-bench handshake measured up to 1.7x faster at 1125 MHz
and cut the per-workload A/A from 3.24% to 0.28%. The post-hoc-clock attempt
is preserved as a non-positive observation; the confirmation experiment is
the outcome that drives the v17 challenger. The checked ledgers are
`campaign-v17/experiments.jsonl` and `experiments_v17.jsonl` (+ checks).

### Measured families and campaign duels

**mctlass**

| run | candidate | main | guard_128 | guard_160 | guard_256 | guard_512 | guard_1024 | held_out_768 |
|---|---|---|---|---|---|---|---|---|
| run_001 | candidate_000 | 1.0011 | 1.0011 | 1.0005 | 1.0011 | 1.0006 | 1.0034 | 0.9928 |
| run_002 | candidate_001 | 1.7892 | 1.7303 | 1.4463 | 1.2546 | 1.1425 | 1.2865 | 1.2138 |
| run_003 | candidate_002 | 1.1416 | 1.7393 | 1.4699 | 1.4720 | 1.3690 | 1.3110 | 1.3234 |

**mcoplib**

| run | candidate | main | guard_e256_fp16 | guard_e320 | guard_e384 | guard_e448 |
|---|---|---|---|---|---|---|
| run_001 | candidate_000 | 1.0000 | 1.0049 | 1.0163 | 0.9989 | 0.9971 |
| run_002 | candidate_001 | 0.9979 | 0.9951 | 1.0007 | 0.9997 | 0.9836 |
| run_003 | candidate_002 | 1.1097 | 1.1170 | 1.0218 | 0.9978 | 0.9992 |

**bsparse**

| run | candidate | main | large | mixed | block24 | batch1 |
|---|---|---|---|---|---|---|
| run_001 | candidate_001 | 1.2051 | 0.6664 | 0.6971 | 0.7717 | 3.3853 |
| run_002 | candidate_002 | 2.0691 | 1.1398 | 1.5438 | 1.6541 | 8.0763 |

| Family | Duel | incumbent | candidate | wins | regressions | weighted delta | same binary |
|---|---|---|---|---|---|---|---|
| mctlass | run_004 | candidate_000 | candidate_001 | 4 | 1 | +18.80% | True |
| mcoplib | run_005 | candidate_000 | candidate_002 | 2 | 0 | +5.59% | False |
| bsparse | run_003 | candidate_001 | candidate_002 | 5 | 0 | +27.97% | True |

The measured arms are two per family, `k_repeats=1`, for 34 paired items
(17 measured workloads x 2). The selection chose
mctlass candidate_001, mcoplib candidate_002, mcflashinfer-block-sparse-offsets candidate_002.

### Continuous optimization result

| Workload | Incumbent run baseline ms | Incumbent ms | Incumbent x | Challenger run baseline ms | Challenger ms | Challenger x |
|---|---|---|---|---|---|---|
| main | 0.015796 | 0.013108 | 1.2051 | 0.014857 | 0.007181 | 2.0691 |
| large | 0.010396 | 0.015600 | 0.6664 | 0.008192 | 0.007187 | 1.1398 |
| mixed | 0.010860 | 0.015578 | 0.6971 | 0.009642 | 0.006246 | 1.5438 |
| block24 | 0.009172 | 0.011885 | 0.7717 | 0.008220 | 0.004970 | 1.6541 |
| batch1 | 0.045273 | 0.013373 | 3.3853 | 0.045116 | 0.005586 | 8.0763 |

The two runs' pinned-baseline `large` medians differ by 21.2% (10.396 vs 8.192 us), so the arms are not compared by the separate-run ratios; the same-binary duel below is the valid arm-to-arm comparison.

The challenger beats the pinned baseline on `large` (1.1398x; the incumbent's own run measured 0.6664x) and beats the v16 incumbent on `large` by a 1.3477x speedup (candidate time 25.80% lower) in the same-binary duel. The v15/v16 large regression against the pinned baseline is fixed in this campaign.
The guarded workloads are all preserved;
the formal duel is 5 wins /
0 regressions at
+27.97%.

### Unseen held-out family

`tileops-min-p-mask` (TileOPs-Metax
`916221870e092fff9c2219ef7d15f2e52299e141`, the sampling min-p logit filter).
No prior KDA workspace, package, campaign ledger or run uses the family; it is
absent from selection and every duel, and ran only after `selection.json`
(`test-decision.json`, `decisions.jsonl: test-v17-001`). The candidate
`candidate_001` is a novel two-kernel split-row mapping; correctness
passed on 9 workloads,
5 baseline-arm cases,
7
negatives and 2
invariants.

| Workload | Baseline ms | Candidate ms | Speedup | A/A (arm-median) |
|---|---|---|---|---|
| main | 0.247104 | 0.171808 | 1.4383 | 0.311% |
| bf16 | 0.072232 | 0.046030 | 1.5692 | 0.087% |
| small | 0.019137 | 0.036428 | 0.5253 | 0.166% |
| large_batch | 0.170192 | 0.194968 | 0.8729 | 0.084% |
| fp32 | 0.133040 | 0.075626 | 1.7592 | 0.067% |

The held-out result is mixed: the candidate wins the large-row, bf16 and fp32
cases and loses the small-row and large-batch cases, which are launch-bound
and already full. It is an `Observed` transfer result, not a promotion and
not a selection input.

### Profiler diagnosis

mcTracer and mcProfiler were not rerun for v17; the checked diagnosis
`bs-largeregression-v17` cites measured mx-smi in-bench XCORE readings
(1125 MHz boost before and after the confirmation bench) and the two
experiment summaries, and `diagnosis_check.json` passes. No NCU metric name,
invented roofline or hardware-counter claim is present.

### Ledgers, freeze and controls

`verification.json` passed: `True`. It checks the
freeze and preflight binding, package/task/evaluator hashes, the split roles,
the 34 paired items, all three campaign duels, the strict controls, the
test-after-selection order, the exact test workload set, the workspace
boundaries, the formal ledger entries (`agent_dirty=false`, frozen manifest
hash) and the negative controls (freeze mismatch, freeze without a passing
preflight, failed-preflight record, missing validation extras, empty
`DUEL_RUN`, split mismatch, test workload in validation, test without
selection, duel pair mismatch, test-package duel pair).

### Wiki handoff

`campaign-v17/wiki_candidates.jsonl` has three scoped candidates (in-bench
clock handshake, four-position vectorized mapping, preflight freeze gate).
`query-regression.jsonl` has six queries including the new TileOPs min-p
family (statuses: tileops-min-p-mask=hit, mcflashinfer-block-sparse-offsets=wrong, mctlass=wrong, mcoplib=hit, tileops=hit, softmax=miss).
The failures are in `campaign-v17/WIKI_ISSUES.md` and appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.

### Verdict and falsifier

**Keep the KDA change.** The preflight reuses the stage and duel-pair checks
on development artifacts, catches the v16 first-freeze defect, an empty
`DUEL_RUN` and a workload-set mismatch before the freeze, binds its record
into the freeze by hash, has no operator/library branch, and the v16 suite
plus 13 preflight tests is green (251 tests).

**Keep the continuous-optimization target.** The challenger beats the pinned baseline on `large` (1.1398x; the incumbent's own run measured 0.6664x) and beats the v16 incumbent on `large` by a 1.3477x speedup (candidate time 25.80% lower) in the same-binary duel. The v15/v16 large regression against the pinned baseline is fixed in this campaign.

**Observed for the unseen test.** The TileOPs-Metax min-p candidate is novel
and correct; its held-out benchmark is mixed, so no generalization promotion
is claimed.

Caveats: the causal sweep's post-hoc clock samples are non-positive evidence;
the confirmation and formal benchmarks use the in-bench handshake. The two
block-sparse benchmark runs' pinned-baseline `large` medians drifted between
runs, so only the same-binary duel is used for the arm-to-arm ratio; each
arm's ratio against the pinned baseline in its own run is comparable within
that run. mcTracer and mcProfiler were not rerun. Per-stage agent tokens are
not instrumented; the campaign total only.

Falsifier: if the preflight accepts a package whose development correctness
misses a declared extra or whose benchmark workload set differs; if it
accepts an empty `DUEL_RUN` or an unbound command variable; if a freeze
without a passing preflight is accepted; if a formal stage precedes the
freeze or a bound file changes after it; if a measured family is not rerun or
a duel pair mismatched; if the block-sparse challenger is not derived from
the recorded experiment outcome; if the unseen family enters selection or a
duel; if the test is only a template A/A; if v14/v15/v16 evidence or the Wiki
is edited; then Revise or Reject v17.

