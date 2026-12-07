# RSI v21 — toolchain determinism probe, measured vLLM/TileKernels and a sixth-library unseen test

Status: planned on branch `rsi/v21` from `rsi/v20` at `21b2ca2`. This document
is written before implementation; the result is appended only after the C500
evidence exists.

v21 makes one major, reversible KDA change: a generic toolchain-determinism
probe. The v20 mctlass finding (one source hash and one exact build command
produced several binaries across identical idle builds) is a toolchain
property, not a kernel result. The probe records two clean (or idle) builds of
a declared source+build command with hashes, sizes, wall times and compiler
identity, classifies the toolchain `deterministic` / `nondeterministic` /
`not_tested`, and binds that record into the formal build guard and the
campaign lineage. A guard may declare its replay `not_required` only with a
nondeterministic probe and a declared retry policy; the pre/post identity check
is never weakened. The evaluation reruns the six v20 measured families, makes
TileKernels-Metax batched transpose a measured family, and adds a sixth-library
unseen test from TileLang-Metax top-k.

## Scope

### 1. Toolchain determinism probe (the major change)

`scripts/build_determinism.py` is a small, operator-neutral module:

- `compiler_identity(workspace, env, name)` resolves the declared compiler on
  `PATH` (or `CUCC_PATH/bin`) and records its path, version line and content
  hash. A missing compiler is `not_tested`, never a stage failure.
- `probe(...)` runs the declared build command twice. `clean` removes the
  build directory before each run; `idle` reuses the formal build directory
  (the cheap-family replay). Each run re-reads the build manifest and
  `verify_build` hashes; the record carries source/binary hashes, binary sizes,
  wall times, exit codes and the raw logs. The formal artifact is snapshotted
  and restored, so a probe can never silently replace the measured binary.
- Classification: `deterministic` when both runs succeed and produce identical
  source and binary hashes; `nondeterministic` when both succeed with different
  hashes; `not_tested` with a reason for a missing compiler, a missing manifest
  or artifact, or a failed build. A nondeterministic record must declare
  `retry_policy` (`max_attempts >= 1`, `identity_check: "pre_post"`).
- CLI: `kda.py build-determinism --platform metax --workspace DIR --manifest
  PATH --build-dir PATH --output PATH [--mode clean|idle] [--compiler NAME]
  [--retry-max-attempts N] [--timeout S] [--artifact PATH ...] -- COMMAND`.
  Exit 0 when the probe reached a classification; `not_tested` is recorded,
  not hidden. Exit 3 on malformed inputs.
- Binding: `kda.py run --stage build --build-guard --build-guard-determinism
  PATH` adds `determinism {path, sha256, state, retry_policy, compiler}` to the
  guard record. `combine` rejects `replay.mode: not_required` without a
  nondeterministic probe and a valid retry policy, and `campaign._check_build_guard`
  rejects a lineage arm whose guard skips the replay without that evidence.
  A deterministic toolchain may still use the idle replay exactly as before.
- Tests: deterministic pair, nondeterministic pair with and without a retry
  policy, missing compiler, missing manifest/artifact, differing sizes, idle
  mode, guard binding and the `not_required` rejection in `combine` and in the
  campaign lineage check.

### 2. Sixth-library unseen test: TileLang-Metax top-k

TileLang-Metax at `d023287` (`examples/topk/example_topk.py`, `tl_topk`) is
the sixth library. No prior KDA task, package, campaign ledger or run uses
TileLang-Metax or top-k; it is not McFlashInfer, TileOPs, flashattn,
vLLM-MetaX or TileKernels-Metax, and not the excluded operator set
(mctlass, mcoplib, softmax, FlashMLA, cumprod, rmsnorm, gemm).

- Baseline class `library-baseline`: the example's per-tile work mapping (a
  `blk_m`-row tile, one full-row fragment, `topk` serial reduce-max passes with
  the selected index masked) ported to a standalone CUDA-C++ runner. The
  example's mask-all-equal tie behavior is documented and replaced by
  single-index masking so it matches the declared contract.
- Candidate: a per-row tournament tree built once, then `topk` root
  extractions with a 7-step path update; the comparator carries the declared
  tie rule. It is a novel source, both arms compile into one binary.
- Correctness: independent NumPy reference; exact gate/index match on the
  declared semantics (descending value, ties to the smaller index; the
  contract states the rule); negatives (ascending order, masked-max only,
  topk-1, shifted index, uninitialized tail) and invariants (input unchanged,
  repeat calls bit-equal, invalid shape rejected).
- Workloads: `main` (M=320, N=128, k=6), `large` (M=4096, N=1024, k=8), `wide`
  (M=512, N=4096, k=4), `tall` (M=8192, N=256, k=6), `batch_large`
  (M=16384, N=128, k=6).
- Test-only: absent from measured workloads, selection and duels; runs only
  after `selection.json`. If the package or candidate cannot be built, the
  campaign records the blocker and stops without a generalization claim.

### 3. Continuous optimization: vLLM and TileKernels measured

- vLLM `silu_and_mul` keeps the v20 incumbent `flat vector-grid`. The v20
  experiment ledger refuted vec2 and the persistent grid and left the narrow
  block inconclusive; the pre-registered duel tied at -0.49%. v21 reruns the
  same two arms as the regression and keeps the incumbent on a documented tie;
  no win is claimed on a tie.
- TileKernels-Metax batched transpose becomes a measured family. The XOR-
  swizzled candidate (v20 test, 1.046-1.094x) is the challenger; the library
  mapping is the incumbent. A pre-registered duel decides the arm; the v20
  result is the baseline, not a promotion.

### 4. Campaign and evidence

Campaign `rsi-v21-continuous`: frozen manifest, checked preflight, clean-commit
freeze with tool hashes, candidate lineage, seven measured families (mctlass,
mcoplib, block-sparse, min-p, flashattn, vLLM, TileKernels) and one
sixth-library test. The determinism probe is bound into every lineage build
guard and recorded for every measured family. Two measured arms per family,
`k_repeats=1`, one pre-registered duel pair per family; the test package has
none. The frozen A/A estimator and 3.0% threshold are reused. Freeze check
before every formal stage; test after selection. Negative controls: a
`not_required` replay without a probe, a deterministic probe with
`not_required`, a probe hash mismatch, plus the v20 freeze/preflight/lineage/
build-guard/evidence controls. The v20 evidence is not edited.

## C500 plan

| Role | Family/library | Package | Workspace | Device |
|---|---|---|---|---|
| measured | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v21/mctlass-dense-gemm` | 2 |
| measured | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v21/mcoplib-moe-gate` | 3 |
| measured | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v21/mcflashinfer-block-sparse-offsets` | 3 |
| measured | TileOPs min-p mask | `tileops-min-p-mask-v19` | `metax-tasks/v21/tileops-min-p-mask` | 4 |
| measured | flashattn layer norm | `flashattn-layer-norm-v19` | `metax-tasks/v21/flashattn-layer-norm` | 4 |
| measured | vLLM-MetaX silu-and-mul | `vllm-silu-and-mul-v20` | `metax-tasks/v21/vllm-silu-and-mul` | 5 |
| measured | TileKernels batched transpose | `tilekernels-batched-transpose-v20` | `metax-tasks/v21/tilekernels-batched-transpose` | 5 |
| test (unseen) | TileLang-Metax top-k | `tilelang-topk-v21` | `metax-tasks/v21/tilelang-topk` | 6, after selection |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, frozen 3.0% A/A threshold, shared burst, XCORE warm
  handshake, same source/build/binary/environment.
- Builds are serialized by the build guard; independent families may benchmark
  concurrently on distinct devices, each with its own clock handshake.
- Token accounting: per-stage tokens are not instrumented; the campaign total
  and each stage's attempts are recorded, stated as such.

## Tests

- New `tests/test_build_determinism.py`: deterministic pair, nondeterministic
  pair, missing retry policy, missing compiler, missing manifest/artifact,
  size/hash mismatch, idle mode, CLI record, guard binding, `combine` and
  campaign-lineage rejection of an unproven `not_required` replay.
- The v20 suite stays green; report the count.

## Generalization plan

The seven measured families are seen; they are not transfer evidence. The
TileLang-Metax top-k family is a sixth, disjoint library family, hash-bound at
freeze, absent from selection/duel, and run only after selection. The unseen
test must produce a novel candidate source, correctness (positive matrix +
negatives + invariants), source/binary hashes, device/clock evidence and an
in-process benchmark against the pinned baseline. If no real unseen task can be
built or the candidate cannot pass correctness, record the blocker and stop
without a generalization claim.

## Keep/Revise/Reject

Keep if: the probe classifies a deterministic pair, a nondeterministic pair and
records `not_tested` for a missing compiler/artifact without failing the stage;
the guard refuses a `not_required` replay without a nondeterministic probe and
a declared pre/post retry policy; the lineage check rejects that guard; the
deterministic families keep the idle replay; the v20 suite stays green; all
seven measured families are rerun with one duel pair each; the TileKernels
family is measured with the v20 XOR-swizzled challenger and the vLLM tie keeps
its incumbent; the TileLang top-k test is novel, hash-bound, absent from
selection/duels, and produces a correct candidate with a benchmark; and no
operator branch, parallel framework, or Wiki edit exists.

Falsifier: if the probe fabricates a compiler identity, accepts a missing
artifact as deterministic, or lets `not_required` skip the replay without
evidence; if a lineage arm's guard is accepted without the probe binding; if a
measured family is not rerun or a duel pair is missing/mismatched; if the vLLM
family claims a win on a tie; if the TileKernels family is not measured or its
candidate is not the v20 XOR-swizzled source; if the unseen family was
previously used or enters selection/duel; if the test result is only a
template A/A; if v14-v20 evidence or the Wiki is edited; then Revise or Reject
v21.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14-v20 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the determinism module, CLI, guard binding and lineage check;
   write the tests; run the full suite.
3. Create the v21 workspaces/packages from the v20 ones; run the determinism
   probe for every measured family; build both arms.
4. Write the final manifest with the lineage hashes, commit, preflight, freeze,
   and check the freeze.
5. Run the formal measured rounds and duels after the freeze; check the
   lineage and guard evidence; write selection; run the unseen test after
   selection.
6. Collect and check the campaign evidence; run the negative controls; write
   `docs/evidence/rsi-v21/`, the metax-eval campaign evidence and the Wiki
   handoff; append the result and the verdict here.

## C500 campaign result

The campaign was executed as `rsi-v21-continuous`: manifest
`fb95d978ba4833f3623cd037613e2a2c634708f47125432f50891b1455241865`, split
`28349f7bc9e10703059f10cf3f2576b832f193fd90e30cd16900e405c9dba97c`, preflight
`ad29a504ff45f96df9f9f14d3253c494b1a8283929899a8093d91ede2846c269`, freeze
`2026-12-06T02:50:52.312710+00:00` record
`0b7e4d3288fcb4743789ca415e13efc5e6e52ea3fab76fe9dcc80b5548c60caf`, campaign
code `6dd7fcf60a63c449b2725effb95ff819a52d4667`, tool content
`f98ca671dd1121b1256892abc2a2f1a3eab21dd7f7e69972e18ef4aa4ec17f6e`, Wiki
commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`. The unit suite is green
(328 tests). The freeze names a clean checkout and the measured tool content;
every formal stage's provenance names the same commit and tool hash.

### Toolchain determinism

Eleven probe records were collected. mcoplib, block-sparse, min-p, flashattn,
vLLM, TileKernels transpose and TileLang top-k each produced a deterministic
pair on the first probe. mctlass produced the frozen `326904b2...` binary twice
in each of the first three pairs, then a nondeterministic pair on the fourth:
`f8c1681d...` (first build) against `326904b2...` (second build), with the
declared retry policy `{max_attempts: 16, identity_check: pre_post}`.

The same split appeared in the formal build: the first v21 build attempt
produced `f8c1681d...`, its idle rebuild produced `326904b2...`, and the guard
failed the stage (exit 5). That attempt is preserved in
`campaign-v21/failed-attempts/`. The retry used the nondeterministic probe
record with `not_required` and reproduced the frozen
`326904b2...`/`5c68bfac...` lineage on the next attempt; the guard keeps the
pre/post identity check. The deterministic-pair records remain on disk as
counterexamples to a single-pair conclusion, and
`det-v21-probe-sampling` records the limitation: a two-build probe is a
sample, and the guard's idle replay is the backstop.

### Measured families and campaign duels

| Family | Challenger speedups | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | main 1.7959, guard_128 1.9171, guard_160 1.5924, guard_256 1.4811, guard_512 1.3782, guard_1024 1.4619, held_out_768 1.4150 | 6 | 0 | 37.82% | candidate |
| mcoplib | main 1.1101, guard_e256_fp16 1.1178, guard_e320 1.0169, guard_e384 0.9982, guard_e448 0.9974 | 2 | 0 | 5.42% | candidate |
| block-sparse | main 2.0964, large 1.1543, mixed 1.5554, block24 1.6823, batch1 8.1931 | 5 | 0 | 28.88% | candidate |
| min-p | main 1.4978, bf16 2.1129, small 1.8607, large_batch 0.9967, fp32 2.0308 | 1 | 0 | 10.84% | candidate |
| flashattn layer norm | main 1.0196, hidden2048 1.0653, hidden4096 1.0858, fp32 1.1984, short 3.3385 | 0 | 0 | -0.49% | incumbent |
| vLLM silu_and_mul | main 1.0289, hidden2048 1.0518, hidden4096 1.0795, fp32 0.9927, short 1.0230 | 0 | 0 | -0.18% | incumbent |
| TileKernels transpose | main 1.0565, large 1.0433, wide 1.0504, tall 1.0495, fp32 1.0928 | 5 | 0 | 5.35% | candidate |

The measured arms reproduce the v20 lineage identities exactly in the v21
workspaces (mctlass `326904b2...`/`5c68bfac...`, mcoplib `a88c08c7...`,
block-sparse `d52448b6...`, min-p `99edd0b5...`, flashattn `9d4561d8...`,
vLLM `feb31e4a...`). Every family has one pre-registered duel pair and the 37
measured workloads contribute 74 paired items.

### vLLM and TileKernels

The vLLM family keeps the v20 flat vector-grid incumbent: the rerun preserves
the four winning workloads and the fp32 tie, and the pre-registered duel is 0
wins / 0 regressions at -0.18%. No win is claimed on the tie; the checked
experiment ledger records the narrow-block hypothesis as `inconclusive` and
the duel keeps `candidate_001`.

TileKernels-Metax batched transpose is now a measured family. The XOR-swizzled
candidate (v20 held-out test) is the challenger against the library mapping;
the duel is 5 wins / 0 regressions at +5.35% and selects `candidate_002`. The
v20 result is the baseline, not a promotion; the new measured package is
`tilekernels-batched-transpose-v21`.

### Sixth-library unseen test: TileLang-Metax top-k

The sixth library is TileLang-Metax at `d023287`
(`examples/topk/example_topk.py`, `tl_topk`). No prior KDA task, package,
campaign ledger or run used TileLang-Metax or top-k; the family is absent from
selection and every duel and ran only after `selection.json`. The candidate is
a per-row 4-ary tournament tree built once in shared memory with `topk` root
extractions; the baseline is the example's serial reduce-max mapping ported to
a standalone runner (the example's mask-all-equal tie behavior is documented
and replaced by single-index masking to meet the declared smaller-index
rule).

Correctness passes on 12 workloads (5 measured, 7 edge including k==N, k=1,
duplicate and all-equal ties), the baseline arm, 5 negatives, an all-equal tie
negative and 4 invariants; the values and indices match the NumPy reference
exactly. The formal test benchmark:

| Workload | Speedup | A/A |
|---|---|---|
| main | 3.4524 | 0.226% |
| large | 4.0807 | 0.074% |
| wide | 22.6166 | 0.198% |
| tall | 0.7563 | 0.103% |
| batch_large | 0.2396 | 0.056% |

The candidate wins the large-`N` workloads and regresses `tall` and
`batch_large`; it is an observed transfer result, not a promotion, and
`det-v21-tilelang-shape-split` records the shape split.

### Verification, caveats and handoff

`verification.json` passed: 21 checks and 13 negative controls, covering the
freeze/preflight/lineage bindings, the 14 lineage guards (each carrying a
determinism binding whose probe hash and state match), the 7 duels, the
selection and test-decision lineage, the exact test workload set, the
test-after-selection order, the eight workspace boundaries, the formal-stage
campaign ids, the experiment ledger and the determinism records. The negative
controls include a `not_required` replay without a probe, a deterministic
probe used to excuse a skip, a probe hash mismatch, and the v20 freeze,
lineage, stage, duel and workspace controls. `campaign-evidence` passed on the
live `campaign-v21/` directory (65 stage records); `freeze-checks.jsonl`
records the 53 persisted per-stage checks (the ledger was rebuilt from the
per-stage files after the resume reset the log; retries share a stage label
and the last check per label is retained). Failed attempts are preserved:
the first mctlass build, the missing-env transpose duel, the invalid fp32
transpose A/A round and the development validation attempts.

mcTracer and mcProfiler were not rerun; no profiler or hardware-counter claim
is made. Per-stage agent tokens are not instrumented; `token-usage.json`
records the stage attempts.

The Wiki handoff is outside the Wiki: `wiki_candidates.jsonl` has five scoped
candidates (toolchain determinism probe, mctlass non-reproduction, XOR-swizzled
transpose measured, tournament top-k, campaign determinism binding),
`query-regression.jsonl` has eight queries including the new TileLang family,
and the four query failures (mctlass, flashattn, block-sparse, build
determinism) are in `WIKI_ISSUES.md` and appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.

### Verdict and falsifier

**Keep the KDA change.** The determinism probe is generic and bound into the
build guard and lineage: a `not_required` replay is rejected without a
nondeterministic record and a declared pre/post retry policy, a deterministic
pair cannot excuse a skip, and the campaign lineage re-reads the probe hash.
The formal campaign demonstrates both paths: seven families used the idle
replay, mctlass used the declared retry after the probe found the
`f8c1681d...`/`326904b2...` split. The two-build probe's sampling limitation
is explicit, with the guard's idle replay as the backstop.

**Keep the measured vLLM family and the incumbent.** The v20 flat vector-grid
result is preserved and the duel is a 0/0 tie at -0.18%; the incumbent stays
and no win is claimed.

**Keep the TileKernels family measured.** The v20 XOR-swizzled candidate wins
all five measured workloads (+5.35%, A/A 0.29-1.38%) and is selected by the
pre-registered duel.

**Observed for the sixth-library test.** The TileLang-Metax top-k candidate is
novel, correct and wins three of five formal held-out workloads
(3.45x/4.08x/22.62x) while regressing two (0.76x/0.24x); every A/A is below
0.23%. It is the transfer observation, not a promotion and not a selection
input.

Falsifier: if the probe fabricates a compiler identity, accepts a missing
artifact as deterministic, or lets `not_required` skip the replay without
evidence; if a lineage arm's guard is accepted without the probe binding; if a
measured family is not rerun or a duel pair is missing/mismatched; if the vLLM
family claims a win on a tie; if the TileKernels family is not measured or its
candidate is not the v20 XOR-swizzled source; if the unseen family was
previously used or enters selection/duel; if the test result is only a
template A/A; if v14-v20 evidence or the Wiki is edited. None was observed in
the v21 evidence; the probe-sampling limitation is recorded and does not
weaken the guard.

