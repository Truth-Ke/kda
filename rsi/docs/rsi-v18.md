# RSI v18 — explicit candidate lineage, the min-p small/large-batch target, and a third-library unseen test

Status: planned on branch `rsi/v18` from `rsi/v17` at `042837f`. This document
is written before implementation; the result is appended only after the C500
evidence exists.

v18 makes one major, reversible KDA change: a campaign declares an explicit
`candidate_lineage` record per measured family/arm, so the package-local id
and the family-lineage id of the same candidate are bound by data instead of
prose. The campaign selection, duel pair and test decision must name the
declared ids; a mismatched or incomplete lineage is rejected. The evaluation
continues the seen min-p family (now measured) with a small/large-batch
target, reruns the three measured regression families under the v18 code, and
adds an unseen test from a third library (flashattn, layer norm).

## Scope

### 1. Explicit candidate lineage (the major change)

`scripts/campaign.py` accepts an optional `candidate_lineage` list in the
campaign manifest:

```yaml
candidate_lineage:
  - package_id: <measured package id>
    operator_family: <family>
    candidate_id: candidate_002     # package-local arm id
    lineage_id: candidate_003       # same candidate in the family lineage
    incumbent_id: candidate_001     # package-local id it is compared with
    run_id: run_002                 # the formal run that measured it
    source_sha256: <64 hex>
    binary_sha256: <64 hex>
```

- The record is operator-neutral: package id, family, candidate ids, run id
  and build hashes only. There is no operator, library, shape or tolerance
  branch.
- A package must be a declared measured package; `operator_family` must match
  it; `candidate_id` is unique in the package; `lineage_id` is unique in the
  family; `incumbent_id` is another declared `candidate_id` of the same
  package or the literal `pinned_baseline`; `source_sha256`/`binary_sha256`
  are 64 lowercase hex.
- `campaign.load` validates the schema and returns the records. When the
  manifest declares lineage, every measured package must have at least one
  record, and every record's `run_id` must be unique in the campaign (one
  formal run measures one arm).
- `check_duel_pair` additionally requires a pair `incumbent_lineage_id` and
  `candidate_lineage_id` when lineage exists, and rejects a pair whose
  `(run_id, candidate_id)`/`(run_id, incumbent_id)`/hashes do not match the
  declared records. It also rejects a candidate record whose `incumbent_id`
  differs from the pair's incumbent.
- `check_stage` (the selection branch used by every test stage) additionally
  requires each selected item to carry `package_id`, `candidate_id`,
  `lineage_id` and `run_id` that match a declared measured record when the
  campaign declares lineage. The test decision uses the same check on any
  measured item it names.
- A new `check_lineage_evidence(contract, spec)` verifies every declared
  record against a real build manifest: same package/run and the manifest's
  `source_sha256`/`binary_sha256` equal the declared hashes. `kda.py` gains a
  small `campaign-lineage` command that writes the checked record. This is the
  identity gate that binds the frozen ids and hashes to the formal runs before
  the selection. It is separate from the preflight; neither gate is weakened.
- When the manifest declares lineage, `check_freeze` also requires the freeze
  record's `candidate_lineage_sha256` to equal the canonical record hash, so
  the frozen identity cannot drift after the freeze.

Tests: valid lineage and a passing selection/duel/test-decision; package/
family mismatch; missing incumbent; duplicate `candidate_id`/`lineage_id`; a
duel/evidence hash or run mismatch; the v17-style `candidate_002` package id
mapped to `candidate_003` family id (accepted when declared, rejected when
either id or the run is swapped).

### 2. Continuous optimization: min-p small/large-batch

The v17 `tileops-min-p-mask-v17` package and evaluator are the starting point;
the v17 `split-row` candidate (`candidate_001`, two kernels over
`batch * parts`) is the v18 incumbent. v17 measured `small` 0.5253x and
`large_batch` 0.8729x against the pinned library baseline while `main`/`bf16`/
`fp32` won. The v17 split arm chooses `parts = ceil(SMs / batch)`; `small`
(B=256) and `large_batch` (B=512) therefore run the two-kernel split with
`parts = 1`, paying a second launch and losing the row between the passes.

The v18 experiment measures the candidate cause: the second launch and the
lost per-row cache, not the mask arithmetic. The distinguishing measurement is
a same-binary arm comparison on all five workloads at the in-bench boost clock:
the pinned baseline, the v17 split incumbent, and a new `retain` arm that keeps
a whole row in registers across the max reduction and the mask when the row
fits the CTA's retention budget and the batch already fills the machine;
otherwise it keeps the incumbent split path unchanged. Because the fallback is
byte-for-byte the incumbent mapping, `main`/`bf16`/`fp32` cannot regress by
construction and are re-measured to confirm it.

- The experiment is recorded in the v16/v17 experiment ledger schema with the
  candidate cause, the distinguishing measurement, the real attempt/run refs
  and the outcome; the v18 challenger is derived from that outcome.
- Correctness is mandatory: the NumPy bit-level reference, the package
  negatives and the invariants. Exact bit equality outside the declared 1e-4
  mask boundary; `-inf` for masked values; NaN rows pass through.
- Measurement follows the KDA ABBA protocol: same source/build/binary/
  environment, 8 groups, 2.0 ms window floor, 2.5 ms burst target, the frozen
  3.0% A/A threshold, XCORE clock evidence, one pre-registered duel
  (incumbent vs challenger). No claim is made if the target remains a tie.
- Target: `small` and `large_batch` beat the v17 incumbent by more than the
  frozen A/A threshold while `main`/`bf16`/`fp32` are preserved (no official
  workload below the 3.0% tie threshold against the incumbent).

The v18 min-p package (`tileops-min-p-mask-v18`) is measured: it carries
`candidate_001` (the v17 split source, unchanged) and `candidate_002` (the v18
challenger), the pinned baseline for the benchmark document, and the same
correctness/benchmark evaluator contract. The package lineage maps package
`candidate_001`/`candidate_002` to family `candidate_001`/`candidate_002`
(now measured, the family's first measured campaign).

The three seen measured families are rerun under the v18 code and the v18
lineage (mctlass, mcoplib, bsparse). For bsparse the package-local ids are the
v17 ids (`candidate_001`, `candidate_002`) while the family lineage ids are
`candidate_002` (v16-selected `split_step_qr`, the v17 incumbent) and
`candidate_003` (v17-selected `vec4`); this is the concrete v17-style case the
lineage record now makes explicit. The v17 evidence is the baseline and is not
edited.

### 3. New unseen test: a third library

flashattn (`MetaX-MACA/flashattn` at the Wiki-pinned
`8f279843ce18cb5c1c9e695267e28060d0b6273c`), layer-norm forward
(`csrc/layer_norm/ln_fwd_kernels.cuh` and `csrc/layer_norm/ln.h`). The library
is a third, disjoint library: prior KDA campaigns used McFlashInfer and
TileOPs, and no KDA task/package/ledger/run uses flashattn layer norm. It is
not the excluded set (`mctlass`, `mcoplib`, `softmax`, `FlashMLA`, `cumprod`,
`rmsnorm`, `gemm`) and not the min-p family.

- Baseline class `library-baseline`: the pinned flashattn forward kernel's
  per-row warp mapping (vectorized loads, Welford mean/variance in fp32, then
  the affine transform) ported to a standalone CUDA-C++ runner, with the
  ATen/dropout/residual machinery removed as unused.
- Candidate: a novel work mapping for MACA — one CTA per row group, 16-byte
  vector loads, a fused sum/sumsq block reduction, and an affine epilogue that
  re-reads the row once; a multi-row-per-CTA path for short rows. New code,
  not a template copy.
- Correctness: independent NumPy float32 reference on the raw bits; the
  package declares its tolerance (fp32 ~1e-5, fp16/bf16 ~1e-2 relative),
  negatives (wrong mean sign, biased instead of unbiased variance, ignored
  gamma, epsilon replaced by 1.0, truncated row) and invariants (inputs
  unchanged, repeat calls bit-equal, rows=0 rejected).
- Workloads: `main` (M=4096, N=1024, fp16), `hidden2048` (M=2048, N=2048,
  bf16), `hidden4096` (M=1024, N=4096, fp16), `fp32` (M=1024, N=1024, fp32),
  `short` (M=8192, N=256, fp16).
- Test-only: never in measured workloads, selection or a duel; runs only after
  `selection.json`. If the package or candidate cannot be built, the campaign
  records the blocker and stops without a generalization claim.

### 4. Campaign and evidence

Campaign `rsi-v18-continuous`: frozen manifest, checked preflight, freeze
record binding it, candidate lineage, measured families (mctlass, mcoplib,
bsparse, min-p), and the flashattn layer-norm unseen test. Two measured arms
per family, `k_repeats=1`, 44 paired items (22 measured workloads). Every
measured family has one pre-registered duel pair; the test package has none.
The frozen A/A estimator and the 3.0% threshold are reused unchanged. The
freeze check runs before every formal stage. Test after selection. Negative
controls: freeze without preflight, preflight mismatch, lineage id/run/hash
mismatch, missing incumbent, duplicate id, test workload in validation, test
without selection, duel pair mismatch, test-package duel pair.

## C500 plan

| Role | Family/library | Package | Workspace | Device | Runs |
|---|---|---|---|---|---|
| measured (continuous) | TileOPs min-p mask | `tileops-min-p-mask-v18` | `metax-tasks/v18/tileops-min-p-mask` | 1 | run_001 incumbent, run_002 challenger, run_006 duel |
| measured regression | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v18/mctlass-dense-gemm` | 2 | run_001..002, duel run_004 |
| measured regression | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v18/mcoplib-moe-gate` | 1 | run_001, run_003, duel run_005 |
| measured regression | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v18/mcflashinfer-block-sparse-offsets` | 1 | run_001..002, duel run_003 |
| test (unseen) | flashattn layer norm | `flashattn-layer-norm-v18` | `metax-tasks/v18/flashattn-layer-norm` | 1, after selection | run_001 candidate + baseline |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, 3.0% per-workload arm-median A/A threshold, shared
  burst, XCORE warm handshake, same source/build/binary/environment.
- Experiment evidence lives in `campaign-v18/experiments_minp.jsonl` with the
  raw files in the workspace; absolute paths.
- `campaign-v18/preflight-inputs.json`, `campaign-preflight.json`,
  `lineage-inputs.json`, `campaign-lineage.json` and the freeze record's
  bindings are the gate evidence.
- Token accounting: per-stage tokens are not instrumented in this harness; the
  campaign total and each stage's attempts are recorded, stated as such.

## Tests

- New: `tests/test_campaign_lineage.py` — valid lineage and selection; package/
  family mismatch; missing incumbent; duplicate package id; duplicate lineage
  id; duel run/hash mismatch; evidence run/binary mismatch; the
  `candidate_002`/`candidate_003` v17 case; freeze lineage binding; CLI exit
  codes.
- Existing v17 suite stays green (251 tests); report the new count.
- No operator branch in `campaign.py`, `kda.py`, `duel_evidence.py`,
  `benchmark_evidence.py`, `paired_stats.py`, `experiment_ledger.py`.

## Generalization plan

- The four measured families are seen; they are not transfer evidence. The
  unseen flashattn layer-norm family is a third, disjoint library family,
  hash-bound at freeze, absent from selection/duel, and run only after
  selection.
- The unseen test must produce a novel candidate source, correctness (positive
  matrix + negatives + invariants), source/binary hashes, device/clock
  evidence and an in-process benchmark against the pinned baseline.
- If no real unseen task can be built or the candidate cannot pass
  correctness, record the blocker and stop without a generalization claim.

## Keep/Revise/Reject

Keep if: the lineage record is generic (no operator/library branch), binds
package and family ids with run/source/binary hashes, is required by the
selection, the duel pair and the test decision, rejects every mismatch, and
its evidence check passes on the real formal runs; the freeze binds the
lineage hash; the v17 preflight/freeze/duel gates are unchanged; the v17 suite
is green; the min-p experiment is recorded with real boost-clock evidence and
its outcome drives the challenger; the min-p challenger improves `small` and
`large_batch` by more than the frozen threshold while preserving
`main`/`bf16`/`fp32`; all measured families are rerun under v18 with one duel
pair each and 44 paired items; the unseen flashattn family is established,
hash-bound, absent from selection/duels, and produces a novel correct
candidate with a benchmark; and no operator branch, parallel framework, Skill
tree, MCTS/RL default or Wiki edit exists.

Falsifier: if a mismatched lineage is accepted by the selection, a duel or the
test decision; if the lineage evidence accepts a wrong run or binary hash; if
a formal stage precedes the freeze or a bound file changes after it; if the
min-p target is claimed on a tie; if a measured family is not rerun or a duel
pair is missing/mismatched; if the min-p challenger is not derived from the
recorded experiment outcome; if the unseen family was previously used or
enters selection/duel; if the test result is only a template A/A; if
v14/v15/v16/v17 evidence or the Wiki is edited; then Revise or Reject v18.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14/v15/v16/v17 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the lineage record, selection/duel/test-decision checks, evidence
   CLI, freeze binding and tests; run the full suite.
3. Create the v18 min-p package/workspace; run the retention experiment with
   raw boost-clock evidence, record the checked ledger and build the
   challenger from the outcome.
4. Create the v18 regression workspaces and the flashattn unseen package/
   workspace/evaluator; run development pretests only.
5. Freeze the campaign through the preflight gate; run the measured rounds and
   duels; check the lineage evidence; write selection; run the unseen test
   after selection.
6. Verify freeze hashes, preflight and lineage bindings, package hashes,
   split, paired items, duel pairs, ledgers, experiment evidence and negative
   controls; write `docs/evidence/rsi-v18/`, the metax-eval campaign evidence
   and the Wiki handoff; append the result and the verdict here.

## C500 campaign result

The campaign was executed as `rsi-v18-continuous`: manifest
`599d2b03eb8173fe2868c5d020e93e840b582dd52a5ce3d499b7881b671336f0`, split
`e1dcd517fc915634661cb78078b57f3e5dcf1cc2bb529b1e7cfd830e9f64c135`, preflight
`a99eccf3ae256a1309768388a233f52b4eb01b9c68a8c3a79cdf5d820148e931`, freeze
`bd42465ccafbaa0d4fa523764e0379471f744953ccdcb30af076eaed6d4f1102`,
candidate lineage
`8e239f742b135da0ad93f196ebad7e1244b0f5898f98a56f5a513537fc23c8d9`, campaign
code `e8dd5c0a5c265e865443cc36b40ad880140db146` (263 unit tests), Wiki commit
`a732292396d61d1dadf14d689c6c5b0d40a05a8b`.

### Candidate lineage gate

The manifest declares eight `candidate_lineage` records, one per measured arm,
with the package-local id, family-lineage id, incumbent id, formal run and the
run's source/binary hashes. The four duel pairs name both lineage ids; the
selection names package id, candidate id, lineage id and run id for every
selected arm; the test decision names the measured selection it is interpreted
against. `campaign-lineage` checked the eight records against the formal build
manifests and passed. The freeze binds the canonical lineage hash, so a
post-freeze identity edit is a new campaign. The concrete v17-style case is
declared and exercised: the block-sparse package's `candidate_002` is the
family lineage's `candidate_003`, both in the record and in the selected arm.

The unit suite is green: 251 v17 tests plus 12 lineage tests = 263. The
negative controls in `verification.json` all reject: a selection lineage-id
swap, a selection run-id swap, a freeze without preflight, a freeze lineage-hash
mismatch, a test workload in validation, a test stage without selection, a
test-package duel, a missing lineage evidence run, and a duel-pair id swap.

### Experiment loop

One checked experiment (`minp-retain-v18`, `supported`) was recorded before the
challenger was designed. The distinguishing measurement is a same-binary
comparison of the pinned baseline, the v17 split incumbent and the retention
arm on the five min-p workloads at 1125 MHz boost, every A/A below the frozen
threshold:

| Experiment | Cause | Observed (retain vs split) | Outcome |
|---|---|---|---|
| minp-retain-v18 | the two-kernel split with `parts=1` pays a second launch and loses the row between kernels on the small-row and large-batch cases | small 1.7849x, large_batch 1.1487x, main 0.9989x, bf16 1.0024x, fp32 0.9983x; A/A max 0.549% | `supported` |

The challenger is the one-kernel register-retention arm derived from that
outcome; it keeps every whole vector in registers across the max reduction and
the mask when the row fits the 64 KiB per-CTA budget and the batch already
fills the machine, and otherwise runs the v17 split mapping unchanged.

### Measured families and campaign duels

**mctlass**

| run | candidate | main | guard_128 | guard_160 | guard_256 | guard_512 | guard_1024 | held_out_768 |
|---|---|---|---|---|---|---|---|---|
| run_001 | candidate_000 | 1.0007 | 0.9989 | 1.0005 | 0.9994 | 0.9995 | 1.0029 | 0.9929 |
| run_002 | candidate_001 | 1.7918 | 1.9000 | 1.5861 | 1.4738 | 1.3699 | 1.4578 | 1.4102 |

**mcoplib**

| run | candidate | main | guard_e256_fp16 | guard_e320 | guard_e384 | guard_e448 |
|---|---|---|---|---|---|---|
| run_001 | candidate_000 | 1.0000 | 1.0043 | 1.0162 | 0.9987 | 0.9966 |
| run_003 | candidate_002 | 1.1095 | 1.1127 | 1.0241 | 0.9963 | 0.9993 |

**bsparse**

| run | candidate | main | large | mixed | block24 | batch1 |
|---|---|---|---|---|---|---|
| run_001 | candidate_001 (lineage candidate_002) | 1.6706 | 0.8862 | 1.0560 | 1.1134 | 3.5953 |
| run_002 | candidate_002 (lineage candidate_003) | 2.0878 | 1.1430 | 1.5657 | 1.6876 | 8.1682 |

**minp**

| run | candidate | main | bf16 | small | large_batch | fp32 |
|---|---|---|---|---|---|---|
| run_001 | candidate_001 (v17 split) | 1.4969 | 2.1191 | 0.5390 | 0.8958 | 2.0227 |
| run_002 | candidate_002 (retain) | 1.4975 | 2.1169 | 0.9623 | 1.0274 | 2.0221 |

| Family | Duel | incumbent | candidate | wins | regressions | weighted delta | same binary |
|---|---|---|---|---|---|---|---|
| mctlass | run_004 | candidate_000 | candidate_001 | 6 | 0 | +27.08% | True |
| mcoplib | run_005 | candidate_000 | candidate_002 | 2 | 0 | +5.65% | False |
| bsparse | run_003 | candidate_001 | candidate_002 | 5 | 0 | +29.21% | True |
| minp | run_006 | candidate_001 | candidate_002 | 2 | 0 | +12.70% | True |

The measured arms are two per family, `k_repeats=1`, for 44 paired items
(22 measured workloads x 2). The selection chose mctlass candidate_001,
mcoplib candidate_002, block-sparse candidate_002 (lineage candidate_003) and
min-p candidate_002; the unseen family is absent from the selection.

### Continuous optimization result

The v18 challenger improves both v17 targets against the v17 split incumbent
and preserves the three winning workloads:

| Workload | v17 incumbent x vs pinned | v18 challenger x vs pinned | challenger vs incumbent (duel) |
|---|---|---|---|
| main | 1.4969 | 1.4975 | tie (within 3%) |
| bf16 | 2.1191 | 2.1169 | tie |
| small | 0.5390 | 0.9623 | candidate win (1.785x) |
| large_batch | 0.8958 | 1.0274 | candidate win (1.147x) |
| fp32 | 2.0227 | 2.0221 | tie |

The pre-registered duel is 2 wins / 0 regressions at +12.70%; the two wins are
exactly `small` and `large_batch`, and `main`/`bf16`/`fp32` are within 0.6% of
the incumbent. Against the pinned baseline the challenger moves `small` from
0.539x to 0.962x and `large_batch` from 0.896x to 1.027x; `small` remains
slightly below the pinned baseline, so the result claims a large improvement
against the v17 incumbent, not a `small` win over the library baseline.

### Unseen held-out family

`flashattn-layer-norm` (flashattn at
`8f279843ce18cb5c1c9e695267e28060d0b6273c`, the layer-norm forward). No prior
KDA workspace, package, campaign ledger or run uses the family; it is absent
from the selection and every duel, and ran only after `selection.json`
(`test-decision.json`, `decisions.jsonl: test-v18-001`). The candidate
`candidate_001` is a novel adaptive warp-per-row / CTA-per-row sum/sumsq
mapping. Correctness passed on 9 workloads (5 measured + 4 edge), 5
baseline-arm cases, 5 negatives and 3 invariants.

| Workload | Baseline ms | Candidate ms | Speedup | A/A (arm-median) |
|---|---|---|---|---|
| main | 0.136832 | 0.133488 | 1.0250 | 0.109% |
| hidden2048 | 0.095208 | 0.090144 | 1.0562 | 0.061% |
| hidden4096 | 0.151016 | 0.138944 | 1.0869 | 0.060% |
| fp32 | 0.035504 | 0.029936 | 1.1861 | 0.024% |
| short | 0.239360 | 0.070264 | 3.4062 | 0.082% |

The held-out candidate is correct and wins all five workloads; it is an
`Observed` transfer result, not a promotion and not a selection input.

### Verification, caveats and handoff

`verification.json` passed `True`: freeze and preflight binding, the lineage
evidence check, package/task/evaluator hashes, the split roles, 44 paired
items, all four campaign duels, the strict controls, the test-after-selection
order by the selection's decision timestamp, the exact test workload set, the
workspace boundaries and the formal ledgers. One formal mctlass `run_002`
build produced an outlier binary while another cucc was compiling; two idle
rebuilds reproduce the declared hash, the run was rebuilt and its
validate/benchmark/duel rerun, and the earlier attempts are preserved. The
mcoplib duel runs two modules in one process (`same_binary=false`), as in v17;
the campaign check allows it and every per-arm hash, policy and workload check
still applies. mcTracer and mcProfiler were not rerun; no profiler or
hardware-counter claim is made. Per-stage agent tokens are not instrumented;
`token-usage.json` records the real KDA stage attempts instead.

The Wiki handoff is outside the Wiki: `campaign-v18/wiki_candidates.jsonl`
has three scoped candidates (candidate lineage gate, register retention for
small rows, row-byte-adaptive layer norm), `query-regression.jsonl` has seven
queries including the new flashattn layer-norm family, and the four query
failures (flashattn layer norm wrong, block-sparse wrong, mctlass wrong,
softmax miss) are in `campaign-v18/WIKI_ISSUES.md` and appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.

### Verdict and falsifier

**Keep the KDA change.** The lineage record is generic (no operator, library,
shape or tolerance branch), binds package and family ids to real run ids and
hashes, is enforced by the selection, the duel pairs and the test decision, is
checked against the formal build manifests and is bound into the freeze; the
v17 preflight/freeze/duel gates are unchanged and the suite is green (263
tests).

**Keep the continuous-optimization target.** The retention challenger beats
the v17 split incumbent on `small` (1.785x) and `large_batch` (1.147x), the
pre-registered duel is 2 wins / 0 regressions at +12.70%, and
`main`/`bf16`/`fp32` are preserved. `small` remains 0.962x versus the pinned
library baseline, so no win over the library is claimed there.

**Observed for the unseen test.** The flashattn layer-norm candidate is novel,
correct (9 workloads, 5 baseline cases, 5 negatives, 3 invariants) and wins all
five held-out workloads (1.025x to 3.406x); it is test-only, so no
generalization promotion is claimed.

Falsifier: if a mismatched lineage is accepted by the selection, a duel or the
test decision; if the lineage evidence accepts a wrong run or binary hash; if
a formal stage precedes the freeze or a bound file changes after it; if the
min-p target is claimed on a tie; if a measured family is not rerun or a duel
pair is missing/mismatched; if the min-p challenger is not derived from the
recorded experiment outcome; if the unseen family was previously used or
enters the selection/a duel; if the test result is only a template A/A; if
v14/v15/v16/v17 evidence or the Wiki is edited; then Revise or Reject v18.
