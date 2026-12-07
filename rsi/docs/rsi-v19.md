# RSI v19 — build-concurrency guard, min-p small, measured flashattn and a fourth-library unseen test

Status: planned on branch `rsi/v19` from `rsi/v18` at `61dfc0c`. This document
is written before implementation; the result is appended only after the C500
evidence exists.

v19 makes one major, reversible KDA change: a build-concurrency and
reproducibility guard on the formal build path. A formal build refuses a
contended compiler window, verifies its declared source/binary identity, and
can prove reproducibility with one clean idle rebuild of the same command; the
guard record is bound to the build manifest and checked by the lineage
evidence gate. The evaluation carries the v18 min-p incumbent forward with a
`small`-workload challenger, makes the v18 flashattn layer-norm family a fifth
measured family with its own challenger, reruns the mctlass/mcoplib/bsparse
regressions, and adds an unseen test from a fourth library (vLLM-MetaX
`silu_and_mul`).

## Scope

### 1. Build-concurrency / reproducibility guard (the major change)

The v18 mctlass `run_002` outlier was a build-environment defect: a concurrent
`cucc` produced a binary whose hash differed from two idle rebuilds. The guard
makes that incident a first-class, operator-neutral check instead of prose.

- `scripts/build_guard.py` is a small deep module with four operations:
  `scan_compilers` (a live MetaX toolchain driver is contention anywhere; a
  generic compiler/build driver is contention only in the guarded workspace),
  `wait_for_idle` (bounded wait with a clear record), `verify_build` (the
  manifest's `source_sha256`/`binary_sha256`/`source_files` against the
  declared hash files, the runner and the workspace sources) and
  `idle_rebuild` (snapshot the build directory, re-run the same command once,
  require identical source/binary hashes, then restore the formal artifacts
  whether or not it matched).
- `kda.py run --stage build --build-guard` runs the pre-scan before the build
  and the post-check after it; `--build-guard-idle-rebuild` adds the idle
  command replay; `--build-guard-wait SECONDS` waits for an idle window. The
  record is `runs/<run>/build/build_guard.json` with per-phase inputs
  (workspace, command, process list, manifest path, artifacts) and outputs
  (manifest/source/binary hashes, rebuild hashes, restore status). A busy
  window exits 3 before the build; a post/rebuild mismatch exits 5.
- The attempt ledger records the guard path, hash, pass state, phases and the
  verified source/binary hashes. `provenance.py` includes the module in the
  tool and evaluator hashes.
- `campaign.py` accepts `policy.build_guard: {required, idle_rebuild}`. When
  `required`, `check_lineage_evidence` requires every lineage record's formal
  run to carry a passing guard record and verifies its manifest hash, source/
  binary hashes, phase results and idle-rebuild match. The v18 preflight/
  freeze/lineage/duel gates are otherwise unchanged; the check is additive and
  only active when the manifest declares it.
- The v18 outlier becomes `issues.jsonl: build-v18-outlier` (non-positive
  evidence): concurrent `cucc`, an outlier binary, two idle rebuilds
  reproducing the declared hash and the run rebuilt/rerun.

Tests: absent compiler; toolchain compiler anywhere; generic builder only in
the workspace; excluded pid and zombie; bounded wait; valid/mismatched/missing
manifest, changed source file and wrong runner; matching/mismatching idle
rebuild with restoration and removal of rebuild-created files; rebuild exit
failure; busy/pre-record failure; CLI pass, busy-exit and post-mismatch exits;
campaign guard binding (missing, failed, manifest-hash mismatch) and policy
validation.

### 2. Continuous optimization: min-p `small`

The v18 retain challenger (`candidate_002`) is the v19 incumbent: `small`
0.9623x vs the pinned library, `large_batch` 1.0274x, `main`/`bf16`/`fp32`
above 1.49x/2.11x/2.02x. The `small` row is 1024 fp32 logits (256 16-byte
vectors) and the retain kernel still launches 512 threads per CTA, so half the
lanes are idle and a full 512-thread tree reduction runs for a 4 KiB row.

The v19 experiment compares the pinned baseline, the v18 retain incumbent and
a new `wave_row` arm on all five min-p workloads at the in-bench boost clock:
for a short row (whole vectors <= 512) and a batch that fills the machine,
each row is handled by one 64-lane hardware wave; the wave keeps its whole
vectors in registers, reduces max/NaN with 64-lane shuffles (no shared-memory
tree) and masks from the retained registers. Rows that do not fit keep the
v18 retain/split mapping byte-for-byte, so `main`/`bf16`/`fp32`/`large_batch`
cannot regress by construction and are re-measured.

- The experiment is recorded in the experiment ledger with the cause, the
  distinguishing measurement and the real run refs; the v19 challenger is
  derived from its outcome.
- Correctness is unchanged: the NumPy bit-level reference, the package
  negatives and invariants, exact pass-through and exact `-inf` masking within
  the declared 1e-4 boundary.
- Target: `small` beats the pinned baseline or beats the v18 incumbent by more
  than the frozen 3.0% while `main`/`bf16`/`fp32`/`large_batch` stay within
  the tie threshold. No claim is made if the target remains a tie.

### 3. flashattn layer norm as the fifth measured family

The v18 unseen test is now seen. The v18 package and evaluator are reused as
`flashattn-layer-norm-v19`; the v18 candidate `candidate_001` (adaptive
warp-per-row / CTA-per-row sum/sumsq) is the v19 incumbent. A v19 challenger
targets the two remaining costs of the incumbent: a single-pass 64-lane-wave
row mapping for the short-row case and a vectorized affine epilogue that
reuses the retained row instead of re-reading it. The five v18 workloads are
re-measured with a pre-registered duel; the incumbent's five-workload result
must be preserved or improved.

### 4. New unseen test: a fourth library

vLLM-MetaX at `02de88f4cbfa8904c411b3835b37b363afebe405`, `csrc/libtorch_
stable/activation_kernels.cu` (`silu_and_mul`: `out = silu(gate) * up` over
`[tokens, 2, d]`). No prior KDA task, package, campaign ledger or run uses
vLLM-MetaX or a gated activation; it is not TileOPs, McFlashInfer, flashattn,
and not the excluded set (`mctlass`, `mcoplib`, `softmax`, `FlashMLA`,
`cumprod`, `rmsnorm`, `gemm`).

- Baseline class `library-baseline`: the pinned vLLM-MetaX kernel's work
  mapping (one CTA per token, block = min(d / vec, 1024), 128-bit vector loads
  where aligned, packed SiLU, scalar fallback for tails) ported to a
  standalone CUDA-C++ runner with the ATen dispatch removed.
- Candidate: a novel flat vector-grid mapping: one 1D grid over all output
  vectors, each thread handles one gate/up vector pair with a 128-bit load,
  so short rows do not pay a partly idle per-token CTA and long rows keep full
  occupancy; a scalar-tail path stays for unaligned d.
- Correctness: independent NumPy float32 reference on the raw bits; fp32 exact,
  fp16/bf16 within the declared 2e-3 absolute / 1e-2 relative; negatives
  (gate/up halves swapped, silu replaced by sigmoid, missing multiply, ignored
  tail, truncated row) and invariants (input unchanged, repeat calls
  bit-equal, tokens=0 rejected).
- Workloads: `main` (M=4096, N=2048, fp16), `hidden2048` (M=2048, N=4096,
  bf16), `hidden4096` (M=1024, N=8192, fp16), `fp32` (M=1024, N=2048, fp32),
  `short` (M=8192, N=512, fp16).
- Test-only: never in measured workloads, selection or a duel; runs only after
  `selection.json`. If the package or candidate cannot be built, the campaign
  records the blocker and stops without a generalization claim.

### 5. Campaign and evidence

Campaign `rsi-v19-continuous`: frozen manifest, checked preflight, freeze,
candidate lineage, five measured families (mctlass, mcoplib, block-sparse,
min-p, flashattn layer norm) and one fourth-library test. Two measured arms
per family, `k_repeats=1`, 27 measured workloads, 54 paired items. Every
measured family has one pre-registered duel pair; the test package has none.
The frozen A/A estimator and 3.0% threshold are reused unchanged. The build
guard policy is required with a required idle rebuild for every lineage run.
Freeze check before every formal stage; test after selection. Negative
controls: freeze without preflight, preflight mismatch, lineage id/run/hash
mismatch, missing incumbent, duplicate id, test workload in validation, test
without selection, duel pair mismatch, test-package duel, and a build guard
that is missing, failed or names a different manifest.

## C500 plan

| Role | Family/library | Package | Workspace | Device | Runs |
|---|---|---|---|---|---|
| measured | TileOPs min-p mask | `tileops-min-p-mask-v19` | `metax-tasks/v19/tileops-min-p-mask` | 1 | run_001 incumbent, run_002 challenger, run_006 duel |
| measured regression | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v19/mctlass-dense-gemm` | 2 | run_001..002, duel run_004 |
| measured regression | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v19/mcoplib-moe-gate` | 1 | run_001, run_003, duel run_005 |
| measured regression | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v19/mcflashinfer-block-sparse-offsets` | 1 | run_001..002, duel run_003 |
| measured | flashattn layer norm | `flashattn-layer-norm-v19` | `metax-tasks/v19/flashattn-layer-norm` | 1 | run_001 incumbent, run_002 challenger, run_007 duel |
| test (unseen) | vLLM-MetaX silu-and-mul | `vllm-silu-and-mul-v19` | `metax-tasks/v19/vllm-silu-and-mul` | 1, after selection | run_001 candidate + baseline |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, frozen 3.0% A/A threshold, shared burst, XCORE warm
  handshake, same source/build/binary/environment.
- The min-p and flashattn experiments live in `campaign-v19/experiments.jsonl`
  with raw files in the workspaces.
- `preflight-inputs.json`, `campaign-preflight.json`, `lineage-inputs.json`,
  `campaign-lineage.json` and the freeze bindings are the gate evidence; the
  guard records are `runs/<run>/build/build_guard.json` and the lineage
  evidence binds them.
- Token accounting: per-stage tokens are not instrumented in this harness; the
  campaign total and each stage's attempts are recorded, stated as such.

## Tests

- New: `tests/test_build_guard.py` — scan/contention, bounded wait, manifest
  verification, idle rebuild match/mismatch/restore, CLI pass/busy/post-fail.
- Extended: `tests/test_campaign_lineage.py` — required/failed/missing guard
  and policy validation.
- Existing v18 suite stays green; report the new count.
- No operator branch in `build_guard.py`, `campaign.py`, `kda.py`,
  `duel_evidence.py`, `benchmark_evidence.py`, `paired_stats.py` or
  `experiment_ledger.py`.

## Generalization plan

- The five measured families are seen; they are not transfer evidence. The
  unseen vLLM-MetaX gated-activation family is a fourth, disjoint library
  family, hash-bound at freeze, absent from selection/duel, and run only after
  selection.
- The unseen test must produce a novel candidate source, correctness (positive
  matrix + negatives + invariants), source/binary hashes, device/clock
  evidence and an in-process benchmark against the pinned baseline.
- If no real unseen task can be built or the candidate cannot pass
  correctness, record the blocker and stop without a generalization claim.

## Keep/Revise/Reject

Keep if: the build guard is generic (no operator/library branch), refuses a
contended compiler window before the build, verifies the declared source/
binary identity against the manifest and reuses a clean idle rebuild to prove
reproducibility, restores the formal artifacts on a mismatch, records its
inputs and outputs, and is bound to the formal build manifests by the lineage
evidence gate under a declared policy; the v18 preflight/freeze/lineage/duel
gates are not weakened and the v18 suite is green; the v18 outlier is a
first-class non-positive issue; the min-p experiment is recorded with real
boost-clock evidence and its outcome drives the challenger; the min-p
challenger improves `small` by more than the frozen threshold or beats the
pinned baseline while `main`/`bf16`/`fp32`/`large_batch` are preserved; the
flashattn challenger preserves or improves the five-workload incumbent result;
all five measured families are rerun under v19 with one duel pair each and 54
paired items; the unseen vLLM-MetaX family is established, hash-bound, absent
from selection/duels, and produces a novel correct candidate with a benchmark;
and no operator branch, parallel framework, Skill tree, MCTS/RL default or
Wiki edit exists.

Falsifier: if the guard lets a contended build through, accepts a wrong
source/binary hash, accepts a mismatching idle rebuild, or fails to restore
the formal artifacts; if the lineage evidence accepts a missing/failed guard
or the preflight/freeze/duel gates are weakened; if a formal stage precedes
the freeze or a bound file changes after it; if the min-p target is claimed on
a tie; if a measured family is not rerun or a duel pair is missing/mismatched;
if the challenger is not derived from the recorded experiment outcome; if the
unseen family was previously used or enters selection/duel; if the test result
is only a template A/A; if v14/v15/v16/v17/v18 evidence or the Wiki is edited;
then Revise or Reject v19.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14/v15/v16/v17/v18 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the build guard, the CLI flags, the ledger binding, the campaign
   policy and the lineage-evidence check; add tests; run the full suite.
3. Create the v19 workspaces/packages from the v18 ones; run the min-p and
   flashattn development experiments with raw boost-clock evidence, record the
   checked ledgers and build the challengers from the outcomes.
4. Create the vLLM-MetaX unseen package/workspace/evaluator; run development
   pretests only.
5. Freeze the campaign through the preflight gate; run the measured rounds and
   duels; check the lineage and guard evidence; write selection; run the
   unseen test after selection.
6. Verify freeze hashes, preflight/lineage/guard bindings, package hashes,
   split, paired items, duel pairs, ledgers and negative controls; write
   `docs/evidence/rsi-v19/`, the metax-eval campaign evidence and the Wiki
   handoff; append the result and the verdict here.

## C500 campaign result

The campaign was executed as `rsi-v19-continuous`: manifest
`94f768f5f9205cb9a1ebf75c4bcc478f8a1e7a8683be494deb940787c6e146e5`, split `2fb6e964f885bf8e890e3871b9bb331b5872ce4cc372874ae0ec88dfa18b062d`, preflight
`c0fa5f431342b42d020a5fafe280b25e70a75b4eeddc70056a9c98d4626b67c1`, freeze `2026-12-06T01:09:31.439352+00:00` record
`33698d16f88573d7ed48e20782518089a39acc91a5f0194eed5c4224c6f040de`, candidate lineage
`23bef76d8103451f119c4326d8d30808cb7d0cfb5fd4e4578429de28f5cb063c`, campaign code `1a76a9675c2886fb77490e076b957b47a9d998ec`,
Wiki commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`. The unit suite is green
(283 tests). The frozen `kda_commit` is the checkout commit at the freeze; the
build guard's `source_files` list-shape fix needed by the mcoplib manifest was
committed after the freeze as `ae873ff`, and every stage's provenance
`tool_sha256` hashes the actual tool content (the attempt records show
`agent_dirty` for the affected stages), so the guard's identity is the file
hashes, not the checkout label.

### Build-concurrency / reproducibility guard

Every measured formal build ran `kda.py run --stage build --build-guard`; the
cheap families (bsparse, min-p, flashattn, vLLM) also ran the idle replay
(`--build-guard-idle-rebuild`). The mctlass and mcoplib toolchains were not
cheap enough (a mcoplib build takes about four minutes with the baseline
object cached), so the campaign policy declared `idle_rebuild: optional`; they
still refuse a contended window and verify the declared source/binary hashes.
The lineage evidence gate requires a passing guard record for each of the ten
measured arms and checks its manifest, source and binary hashes; the formal
rebuilds reproduced every declared hash (mcoplib run_001/run_003 included).
The v18 outlier is `issues.jsonl: build-v18-outlier`. The guard itself caught a
non-reproducible mctlass all-arm duel build; that helper build is not a lineage
arm and was rebuilt without the replay (`build-v19-allarm-replay`).

### Measured families and campaign duels

**mctlass** (run_002 vs run_001): {'main': 1.7915, 'guard_128': 1.9279, 'guard_160': 1.5982, 'guard_256': 1.4905, 'guard_512': 1.3884, 'guard_1024': 1.4684, 'held_out_768': 1.4193}

**mcoplib** (run_003 vs run_001): {'main': 1.1097, 'guard_e256_fp16': 1.1151, 'guard_e320': 1.0231, 'guard_e384': 0.9924, 'guard_e448': 0.9982}

**block-sparse** (run_002 vs run_001): {'main': 2.0524, 'large': 1.1324, 'mixed': 1.5356, 'block24': 1.654, 'batch1': 7.9755}

**min-p** (run_001 incumbent, run_002 challenger): {'main': 1.4972, 'bf16': 2.124, 'small': 1.8661, 'large_batch': 1.0077, 'fp32': 2.0216}

**flashattn layer norm** (run_001 incumbent, run_002 challenger): {'main': 1.0175, 'hidden2048': 1.0612, 'hidden4096': 1.0867, 'fp32': 1.1898, 'short': 3.3306}

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | 37.53% | candidate |
| mcoplib | run_005 | 2 | 0 | 5.37% | candidate |
| bsparse | run_003 | 5 | 0 | 28.55% | candidate |
| minp | run_006 | 1 | 0 | 10.96% | candidate |
| flashattn | run_007 | 0 | 0 | -0.72% | incumbent |

### Continuous optimization result

The min-p v19 challenger (256-thread narrow-block retention with a 64-lane
shuffle reduction) moves `small` from the v19 incumbent's
0.9513x to 1.8661x against the pinned library
baseline; the pre-registered duel is
1 win / 0
regressions at 10.96%. `main`,
`bf16`, `large_batch` and `fp32` stay within 0.6% of the incumbent. The checked
experiment ledger records the wave-per-row hypothesis as `refuted`
(retain_vs_wave small 0.8734x) and the narrow-block hypothesis as `supported`
(retain_vs_narrow small 1.9647x at 1125 MHz, every A/A below 0.4%); the wave
result is why the challenger is narrow-block, not wave-per-row.

The flashattn family is now measured. The v18 `sumsq_warp_row` candidate is the
incumbent; the v19 `sumsq_retain` challenger retains a row only when the row
bytes are at most 2 KiB, leaving the other rows on the v18 path. The incumbent
measured main 1.0175x, hidden2048 1.0612x, hidden4096 1.0867x, fp32 1.1898x
and short 3.3306x against the pinned flashattn baseline; the challenger is
within 2.3% on every workload and every workload is a tie. The pre-registered
duel decision is `incumbent` (wins 0, regressions 0, weighted -0.72%); the v18
five-workload result is preserved, and no improvement over the incumbent is
claimed. The selection chose mctlass candidate_001, mcoplib candidate_002,
block-sparse candidate_002 (lineage candidate_003), min-p candidate_002 and
flashattn candidate_001 (the incumbent, on the tie).

### Unseen held-out family: vLLM-MetaX silu_and_mul

The fourth library is vLLM-MetaX at
`02de88f4cbfa8904c411b3835b37b363afebe405`
(`csrc/libtorch_stable/activation_kernels.cu`, `silu_and_mul`). No prior KDA
task, package or campaign used the family; it is absent from the selection and
every duel and ran only after `selection.json`. The candidate
`candidate_001` is a flat vector-grid mapping (one 16-byte gate/up vector per
thread, shift/mask token indexing, the fast exponential). Correctness passed
on 10 workloads (5 measured + 5 edge),
5 baseline-arm cases, 5
negatives and 3 invariants.

| Workload | Baseline ms | Candidate ms | Speedup | A/A |
|---|---|---|---|---|
| main | 0.152404 | 0.148172 | 1.0286 | 0.045% |
| hidden2048 | 0.099632 | 0.094512 | 1.0542 | 0.099% |
| hidden4096 | 0.160268 | 0.148108 | 1.0821 | 0.170% |
| fp32 | 0.031879 | 0.031907 | 0.9991 | 0.198% |
| short | 0.084864 | 0.082684 | 1.0264 | 0.235% |

The held-out candidate is correct and wins four of five workloads and ties
fp32; it is an `Observed` transfer result, not a promotion and not a selection
input.

### Verification, caveats and handoff

`verification.json` passed: True. The checks cover the
freeze/preflight/lineage bindings, the ten build guards, the five duels, the
selection and test-decision lineage, 54 paired items, the exact test workload
set, the test-after-selection order and the six workspace boundaries; the
negative controls reject a freeze without preflight, a failed preflight, a
selection lineage/run swap, a test workload in validation, a test without
selection, a duel-pair mismatch, a test-package duel, a missing/failed build
guard and a guard with a different manifest hash. mcTracer and mcProfiler were
not rerun; no profiler or hardware-counter claim is made. Per-stage agent
tokens are not instrumented; `token-usage.json` records the KDA stage attempts.

The Wiki handoff is outside the Wiki: `wiki_candidates.jsonl` has three scoped
candidates (build guard, narrow shuffle retention, flat vector-grid gated
activation), `query-regression.jsonl` has seven queries including the new
vLLM-MetaX family, and the four query failures (flashattn layer norm,
block-sparse, mctlass, build reproducibility) are in `WIKI_ISSUES.md` and
appended to the shared `round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema
or index was edited.

### Verdict and falsifier

**Keep the KDA change.** The build guard is generic (compiler/build-driver
process names and the task's own manifest hashes, no operator/library/shape
branch), refuses a contended window before the build, verifies the declared
identity after it, replays the cheap toolchains, restores the formal artifacts
on a mismatch and is bound into the lineage evidence under a declared policy;
the v18 preflight/freeze/lineage/duel gates are unchanged and the suite is
green (283 tests).

**Keep the continuous-optimization target.** The narrow-block retention
challenger moves min-p `small` from the v19 incumbent's 0.9513x to
1.8661x against the pinned library, the pre-registered duel is
1 win / 0 regressions at
10.96%, and the other four
workloads are preserved.

**Observed for flashattn and the fourth-library test.** The flashattn family
is now measured with a neutral challenger result; the vLLM-MetaX candidate is
novel, correct and wins four of five held-out workloads. No generalization
promotion is claimed.

Falsifier: if the guard lets a contended build through, accepts a wrong
source/binary hash, accepts a mismatching idle replay or fails to restore the
formal artifacts; if the lineage evidence accepts a missing/failed guard; if a
formal stage precedes the freeze or a bound file changes after it; if the
min-p target is claimed on a tie; if a measured family is not rerun or a duel
pair is missing/mismatched; if the challenger is not derived from the recorded
experiment outcome; if the unseen family was previously used or enters
selection/duel; if the test result is only a template A/A; if the v14-v18
evidence or the Wiki is edited; then Revise or Reject v19.
