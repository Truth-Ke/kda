# RSI v22 — determinism-probe sampling, resume-safe evidence and a seventh-library unseen test

Status: implemented and evaluated on branch `rsi/v22` from `rsi/v21` at
`e7be1c2`. The plan was written before implementation; the C500 result,
evidence and Keep/Revise/Reject decision are appended at the end.

v22 makes two major, reversible KDA changes. First, the v21 two-build
toolchain probe becomes a declared sampling policy: N build pairs with a
minimum for a deterministic claim, every pair recorded, and a conflict
escalated to `nondeterministic` while the guard's idle replay stays the
backstop. Second, the per-stage freeze-check evidence becomes append-only per
attempt: KDA owns the ledger append, every attempt keeps a unique per-stage
file, and the campaign-evidence check rejects a reset, a rebuilt ledger, a
missing per-stage file or a duplicated output. The continuous campaign reruns
the seven v21 measured families, makes TileLang-Metax top-k a measured family
with the v21 tournament as the incumbent and a shape-adaptive challenger, and
adds an mcTriton-Metax dropout unseen test as the seventh library.

## Scope

### 1. Determinism-probe sampling (the major KDA change)

`scripts/build_determinism.py` keeps its operator-neutral probe and extends it:

- `probe(..., pairs=4, min_pairs=4)` runs up to `pairs` build pairs (two
  builds each). Each pair re-reads the manifest and `verify_build` hashes and
  records source/binary hashes, sizes, wall times, exit codes and raw logs.
  `clean` removes the build directory before each build; `idle` reruns over
  it. The formal artifact is snapshotted and restored as in v21.
- The record carries `sampling {pairs_requested, pairs_completed, min_pairs,
  confidence, escalation}` and `pair_results` (one comparison per pair). A
  `deterministic` state requires every completed pair to be equal and
  `pairs_completed >= min_pairs`; `confidence` is `sampled` only for that
  case. A pair whose source, binary or size differs escalates immediately to
  `nondeterministic` (the conflicting pair marks the toolchain), and a retry
  policy with `identity_check: pre_post` is required. A build that does not
  verify is `not_tested`. Fewer than `min_pairs` completed pairs is
  `not_tested` with an explicit under-sampled problem, never a deterministic
  claim.
- The guard binding carries `schema` and `sampling`. `campaign._check_determinism`
  accepts v1 records for the v21 evidence and rejects a v2 `deterministic`
  record whose sampling is below the minimum or whose escalation is not the
  declared rule. A `not_required` replay still requires a nondeterministic
  record and a valid retry policy; the pre/post identity check is unchanged.
- CLI: `--pairs` and `--min-pairs` (default 4/4). `not_tested` is recorded and
  exits as a tool result, never hidden.
- Tests: deterministic N pairs, a conflicting pair with early escalation,
  N below the minimum, nondeterministic pairs with and without a retry
  policy, missing compiler/artifact/manifest, idle mode, restore, v1 load,
  v2 under-sampled binding rejection, and the guard/lineage `not_required`
  rules.

### 2. Resume-safe evidence (the second major KDA change)

`kda.py campaign-freeze-check` gains `--ledger PATH --label LABEL
--output-dir DIR`. Each invocation writes a unique per-attempt record
`<dir>/<label>.<seq:04d>.json` and appends one line to the ledger with `seq`,
`check_id`, `previous_sha256`, `output`, `output_sha256`, the freeze and
manifest hashes and the checked timestamp. The ledger is opened in append
mode only; KDA never truncates or rebuilds it.

`campaign_evidence.check` gains a `freeze_checks` check:

- ledger `seq` values are contiguous from 1, `check_id`s are unique, and the
  `previous_sha256` chain matches the bytes before each line; a truncated or
  reset ledger (a first line with `seq > 1`) fails;
- every ledger entry names an existing per-stage file inside the live
  campaign directory whose sha256 matches; every per-stage file is named by
  exactly one entry; a missing file, an unledgered file or a duplicated
  output fails;
- a retry may reuse a stage label; its per-attempt file and `seq` are unique,
  so no attempt overwrites another;
- a `reconstructed_from` ledger entry fails: a rebuilt ledger is not
  first-class evidence;
- the freeze-check ledger is required once the stage log contains a formal
  stage.

The v22 formal harness appends through this CLI and never resets the ledger on
resume. `collect` still writes `stage-log.jsonl` as the exact live-ledger
concatenation, so a resume never changes the byte comparison.

Tests: resume (two invocations), retry with the same label, missing
per-stage file, duplicated output, reset log, rebuilt entry, and a formal
stage without the ledger.

### 3. Continuous optimization: TileLang measured, vLLM retained

- TileLang-Metax top-k becomes a measured family. The v21 per-row 4-ary
  tournament (3.45x/4.08x/22.62x on main/large/wide) is the incumbent; the
  challenger is a shape-adaptive mapping: a warp-per-row register selection
  for `N <= 256` (the `tall` 0.7563x and `batch_large` 0.2396x regressions
  come from one block per row rebuilding a padded shared tree) and the
  tournament for larger `N`. Both arms compile into one binary and are timed
  in one process. Correctness is exact; the pre-registered duel decides.
- vLLM `silu_and_mul` keeps the v20 flat vector-grid incumbent; the v21
  rerun is a 0/0 tie at -0.18%. v22 reruns the same two arms as the
  regression and keeps the incumbent on a documented tie; no win is claimed.
- The mctlass/mcoplib/bsparse/min-p/flashattn/TileKernels families are
  rerun from their v21 lineage as the regression, with the frozen hashes.
- The frozen A/A estimator and 3.0% threshold are reused; no tie is a win.

### 4. Seventh-library unseen test: mcTriton-Metax dropout

The six prior unseen libraries are McFlashInfer, TileOPs-Metax, flashattn,
vLLM-MetaX, TileKernels-Metax and TileLang-Metax. The seventh is
mcTriton-Metax at `eb5e9b9a...` (`python/tutorials/04-low-memory-dropout.py`),
a library with no prior KDA task, package, campaign ledger, run or duel.

- Baseline class `library-baseline`: the tutorial's mask-based `_dropout`
  block mapping (one block per 1024-element block, `where(keep, x/(1-p), 0)`)
  ported to a standalone CUDA-C++ runner with the same scalar-per-lane
  mapping.
- Candidate: a float4-vectorized, block-strided mapping that reads the keep
  mask and input as 128-bit vectors, applies the same scale, and stores as
  vectors. Novel source; both arms in one binary and selected by `--arm`.
- Correctness: an independent NumPy reference on a fixed float32 scale
  (`scale = 1/(1-p)` computed on the host, so the operator is exactly
  `keep ? x*scale : 0`), exact bit equality, plus negatives (inverted mask,
  unscaled output, off-by-one shift, uninitialized tail, wrong scale) and
  invariants (input and mask unchanged, repeat calls bit-equal, misaligned
  shape handled by the vector tail, invalid p rejected).
- Workloads: `main` (2^20 elements, p=0.1), `large` (2^24, p=0.25), `wide`
  (2^22, p=0.5), `tall` (2^18, p=0.1), `odd` (1,000,003, p=0.3).
- Test-only: absent from measured workloads, selection and duels; runs only
  after `selection.json`. If the library, the port or the candidate cannot
  be built, the campaign records the blocker and stops without a
  generalization claim.

### 5. Campaign and evidence

Campaign `rsi-v22-continuous`: frozen manifest, checked preflight, clean-commit
freeze with tool hashes, candidate lineage, eight measured packages (the seven
v21 families plus TileLang-Metax labelled `seen`) and one seventh-library test.
Two measured arms per family, `k_repeats=1`, one pre-registered duel pair per
family; the test package has none. Freeze check before every formal stage,
appended through the KDA ledger; test after selection. Negative controls: a
`not_required` replay without a probe, a deterministic probe used to excuse a
skip, a probe hash mismatch, an under-sampled deterministic binding, a reset
freeze-check ledger, a rebuilt freeze-check entry, a missing per-stage file,
plus the v21 freeze/preflight/lineage/build-guard/evidence controls. The v21
evidence is not edited.

## C500 plan

| Role | Family/library | Package | Workspace | Device |
|---|---|---|---|---|
| measured | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v22/mctlass-dense-gemm` | 2 |
| measured | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v22/mcoplib-moe-gate` | 3 |
| measured | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v22/mcflashinfer-block-sparse-offsets` | 3 |
| measured | TileOPs min-p mask | `tileops-min-p-mask-v19` | `metax-tasks/v22/tileops-min-p-mask` | 4 |
| measured | flashattn layer norm | `flashattn-layer-norm-v19` | `metax-tasks/v22/flashattn-layer-norm` | 4 |
| measured | vLLM-MetaX silu-and-mul | `vllm-silu-and-mul-v20` | `metax-tasks/v22/vllm-silu-and-mul` | 5 |
| measured | TileKernels batched transpose | `tilekernels-batched-transpose-v21` | `metax-tasks/v22/tilekernels-batched-transpose` | 5 |
| measured | TileLang-Metax top-k | `tilelang-topk-v22` | `metax-tasks/v22/tilelang-topk` | 6 |
| test (unseen) | mcTriton-Metax dropout | `mctriton-dropout-v22` | `metax-tasks/v22/mctriton-dropout` | 6, after selection |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, frozen 3.0% A/A threshold, shared burst, XCORE warm
  handshake, same source/build/binary/environment.
- Determinism sampling: 4 pairs for every family whose clean build is under
  ~30 s; mcoplib's ~250 s build gets 4 pairs in an early background window so
  the wall-clock cost overlaps package and documentation work. A conflicting
  pair stops the probe early.
- Builds are serialized by the build guard; independent families may benchmark
  concurrently on distinct devices, each with its own clock handshake.
- Token accounting: per-stage tokens are not instrumented; the campaign total
  and each stage's attempts are recorded, stated as such.

## Tests

- `tests/test_build_determinism.py`: deterministic N pairs, conflicting pair
  with escalation, N below minimum, nondeterministic split with and without
  retry, missing compiler/artifact/manifest, idle mode, restore, v1 load,
  v2 binding rejection (under-sampled, wrong escalation), guard and lineage
  `not_required` rules.
- `tests/test_campaign_evidence.py`: two-invocation append, retry with the
  same label, missing per-stage file, duplicated output, reset ledger,
  rebuilt entry, formal stage without the ledger, and the CLI append.
- The v21 suite stays green; report the count.

## Generalization plan

The eight measured families are seen; they are not transfer evidence. The
mcTriton-Metax dropout family is a seventh, disjoint library family,
hash-bound at freeze, absent from selection/duel, and run only after
selection. The unseen test must produce a novel candidate source, correctness
(positive matrix + negatives + invariants), source/binary hashes, device and
clock evidence, and an in-process benchmark against the pinned tutorial
mapping. If no real unseen task can be built or the candidate cannot pass
correctness, record the blocker and stop without a generalization claim.

## Keep/Revise/Reject

Keep if: the probe classifies deterministic sampled N pairs and a conflicting
pair (escalating to the declared retry path), records `not_tested` for a
missing compiler/artifact or fewer than the minimum pairs, and the guard and
lineage still refuse a `not_required` replay without a nondeterministic
record and a pre/post retry policy; the freeze-check ledger is append-only per
attempt and the campaign-evidence check rejects a reset, a rebuild, a missing
per-stage file and a duplicated output; the v21 suite stays green; all eight
measured families are rerun with one pre-registered duel pair each; the vLLM
tie keeps its incumbent; the TileLang challenger is correct and the duel
decides the arm; the mcTriton dropout test is novel, hash-bound, absent from
selection/duels and produces a correct candidate with a benchmark; and no
operator branch, parallel framework or Wiki edit exists.

Falsifier: if the probe fabricates a compiler identity, accepts a missing
artifact as deterministic, claims `deterministic` below the minimum pair
count, or hides a conflicting pair; if `not_required` skips the replay without
evidence; if a lineage arm's guard is accepted without the probe binding; if
the freeze-check ledger is reset or rebuilt and the evidence check passes; if
a measured family is not rerun or a duel pair is missing/mismatched; if the
vLLM family claims a win on a tie; if the TileLang family is not measured or
its incumbent is not the v21 tournament; if the unseen family was previously
used or enters selection/duel; if the test result is only a template A/A; if
v14-v21 evidence or the Wiki is edited; then Revise or Reject v22.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14-v21 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the sampling probe, the append-only freeze-check ledger and the
   evidence check; write the tests; run the full suite.
3. Create the v22 workspaces and packages from v21; add the TileLang adaptive
   arm and the mcTriton dropout port; run the determinism probes.
4. Write the final manifest with the lineage hashes, commit, preflight, freeze,
   and check the freeze.
5. Run the formal measured rounds and duels after the freeze; check the
   lineage and guard evidence; write selection; run the unseen test after
   selection.
6. Collect and check the campaign evidence; run the negative controls; write
   `docs/evidence/rsi-v22/`, the metax-eval campaign evidence and the Wiki
   handoff; append the result and the verdict here.

## C500 campaign result

The campaign was executed as `rsi-v22-continuous`: manifest
`a2bb889b846aa82d3f54e1051fe9b05b1d09ec39799b15c6c2540eded162e828`, split `3868f8febd57af4a4bcd622b42e6acc4074aaef794eb842c5226b011c805c40d`, preflight
`68b740bb00380d4d05a7c0e2c29aec929e5181291bbdeb35aae2b4609e69b44f`, freeze
`2026-12-06T04:42:26.853386+00:00` record
`88e7371235dccf15fbb73c5742f08dd983b45dd8af76d9685d486eae80697c9f`, campaign code
`a4112dc2dd8696fefbec346a470c2d1d6bbc2933`, tool content
`bb2b2dc26471e213d88c73b9a714f0232e410ee5ba902ff66fc716d1859f2fdb`, Wiki working tree
`639db7fd4daf4272faee66173cb46191e4f65137` plus 81 uncommitted paths
(`wiki-state.json`). The unit suite is green (345 tests). The freeze
names a clean checkout and the measured tool content; every formal
stage's provenance names the same commit and tool hash.

### Toolchain determinism sampling

Nine probe records were collected. `flashattn-layer-norm.json` deterministic (4/4, sampled); `mcflashinfer-block-sparse-offsets.json` deterministic (4/4, sampled); `mcoplib-moe-gate.json` deterministic (4/4, sampled); `mctlass-dense-gemm.json` nondeterministic (2/8, conflict); `mctriton-dropout.json` deterministic (4/4, sampled); `tilekernels-batched-transpose.json` deterministic (4/4, sampled); `tilelang-topk.json` deterministic (4/4, sampled); `tileops-min-p-mask.json` deterministic (4/4, sampled); `vllm-silu-and-mul.json` deterministic (4/4, sampled).
mctlass sampled pair 1 equal and pair 2 split (326904b26cc5cab0... vs f8c1681d0e288be6...), so it escalated at 2/8 with `confidence: conflict`, stopped the window on the conflict and kept every record; the retry policy is `{'identity_check': 'pre_post', 'max_attempts': 16}`. A deterministic claim required the declared 4/4 equal clean pairs; there was no under-sampled deterministic record. The build guard's idle replay and pre/post identity check remained the backstop: the seven deterministic families and the unseen test replayed their build, and every mctlass build used the declared not_required retry with the pre/post identity check.

### Resume-safe freeze-check evidence

The freeze-check ledger has 75 append-only entries and 75 unique per-attempt files. Labels with more than one attempt: `campaign-freeze-smoke` x2, `mcflashinfer-block-sparse-offsets-run_001-benchmark` x3, `mcflashinfer-block-sparse-offsets-run_001-build` x3, `mcflashinfer-block-sparse-offsets-run_001-validate` x3, `mcflashinfer-block-sparse-offsets-run_002-benchmark` x3, `mcflashinfer-block-sparse-offsets-run_002-build` x3, `mcflashinfer-block-sparse-offsets-run_002-validate` x3, `mctlass-dense-gemm-run_001-build` x2. Every entry carries `seq`, `check_id`, `previous_sha256`, the per-attempt `output` and `output_sha256`; KDA opens the ledger in append mode only. `campaign-evidence` passed with 72 stage records, the ledger chain, the per-stage files and the stage-log/ledger concatenation checked. The verification's negative controls reject a reset ledger, a rebuilt entry, a missing per-stage file and a duplicated output.

The v21 resume incident is a first-class issue: v21 truncated the freeze-check log at every invocation (including `--resume`) and rebuilt the ledger from 53 per-stage files with the last check per label. v22 never truncates and never rebuilds; a resume appends. The aborted first v22 invocation (a scheduling collision with the mcoplib probe, stopped before any build ran) is preserved in `failed-attempts/formal-scheduling-collision-attempt1/` and is not counted.

### Measured families and campaign duels

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | +31.07% | candidate |
| mcoplib | run_005 | 2 | 0 | +5.40% | candidate |
| bsparse | run_003 | 5 | 0 | +28.25% | candidate |
| minp | run_006 | 1 | 0 | +14.34% | candidate |
| flashattn | run_007 | 0 | 0 | -0.48% | incumbent |
| vllm | run_008 | 0 | 0 | -0.37% | incumbent |
| transpose | run_009 | 5 | 0 | +5.40% | candidate |
| tilelang | run_010 | 3 | 0 | +45.34% | candidate |

All eight measured families reproduced their frozen lineage (16
lineage records checked); the seven v21 families reran as the
regression and TileLang-Metax top-k is the eighth measured family.
The frozen `arm-median-half-split` A/A estimator and 3.0% threshold
were reused, with one pre-registered duel pair per family; no gate
was widened and no tie is claimed as a win. Two bsparse benchmark
rounds were invalidated by the A/A gate (`large` 3.719% and 6.094%
against the frozen 3.0%); the family was re-timed and the third
round is the valid one. Both invalid rounds remain in the stage
attempt logs and the append-only ledger, which is why the bsparse
labels have three attempts.

### TileLang-Metax top-k (new measured family)

The v21 per-row 4-ary tournament is the incumbent and the shape-adaptive challenger is `candidate_002`; the pre-registered duel decides `candidate` with 3 wins / 0 regressions at +45.34% weighted. Per workload (paired delta): main +57.26%, large -0.12%, wide +0.08%, tall +82.92%, batch_large +86.55%. The selected arm is `candidate_002`. The tall and batch_large regressions of the v21 held-out observation are gone while the large-N wins are preserved.

### vLLM silu_and_mul (retained)

The v20 flat vector-grid incumbent and the narrow-block challenger rerun as the regression: the duel is 0 wins / 0 regressions at -0.37% and selects the incumbent `candidate_001`. No win is claimed on the tie.

### Seventh-library unseen test: mcTriton-Metax dropout

mcTriton-Metax dropout, candidate `candidate_001` (vec4) against the tutorial mask-based block mapping: correctness pass True, 12 workloads exact, 5 negatives and 6 invariants. The formal benchmark: main 1.131x (A/A 0.587%), large 1.206x (A/A 0.081%), wide 1.160x (A/A 0.354%), tall 0.995x (A/A 0.350%), odd 1.113x (A/A 0.578%). The test is absent from the measured workloads, selection and duels and ran only after `selection.json`; it is an observed transfer result, not a promotion.

### Verification, caveats and handoff

`verification.json` passed with 22 checks and 18 negative controls, covering the freeze/preflight/lineage bindings, the 16 lineage guards (each with a determinism binding whose probe hash and state match), the eight duels, the selection and test-decision lineage, the exact test workload set, the test-after-selection order, the nine workspace boundaries, the formal-stage campaign ids, the experiment ledger, the determinism records and the resume-safe freeze-check controls. The old task workspaces (v13-v21 and the earlier flashmla/cont-opt/rsi-v10 trees) were removed by the parent's bulk deletion (the parent directory was last modified at 12:57), after the preflight (12:40) and the freeze (12:42); the preflight record is the snapshot taken when they existed, and the v22 formal builds reproduced their frozen lineage hashes. mcTracer and mcProfiler were not rerun; no profiler or hardware-counter claim is made. Per-stage agent tokens are not instrumented; `token-usage.json` records the stage attempts.

The Wiki handoff is outside the Wiki: `wiki_candidates.jsonl` has five scoped candidates, `query-regression.jsonl` has ten queries including the mcTriton family, and the two persisting query failures (block-sparse miss, flashattn layer-norm wrong top-3) plus the mcTriton knowledge gap are in `WIKI_ISSUES.md` and appended to the shared `round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.

### Verdict and falsifier

**Keep the KDA change.** The sampling policy is explicit and bound: eight toolchains reached 4/4 sampled pairs, mctlass escalated a conflicting pair with the declared retry, and the guard/lineage still refuse a `not_required` replay without a nondeterministic record and a pre/post retry policy; the campaign check rejects an under-sampled or wrongly escalated v2 record. The freeze-check ledger is append-only per attempt and the evidence check rejects a reset, a rebuild, a missing per-stage file and a duplicated output, so the v21 resume rebuild ambiguity cannot recur.

**Keep the eight measured families and the pre-registered duels.** Every v21 family reproduced its frozen lineage; TileLang top-k is measured with the v21 tournament as the incumbent; vLLM keeps its incumbent on a documented 0/0 tie; the TileLang adaptive challenger passes correctness and the duel decides the arm.

**Observed for the seventh-library test.** The mcTriton-Metax dropout candidate is novel, correct, hash-bound and runs only after selection; it is the transfer observation, not a promotion.

Falsifier: if the probe fabricates a compiler identity, accepts a missing artifact as deterministic, claims `deterministic` below the minimum pair count, or hides a conflicting pair; if a `not_required` replay skips the pre/post identity check; if a lineage arm's guard is accepted without the probe binding; if the freeze-check ledger is reset or rebuilt and the evidence check passes; if a measured family is not rerun or a duel pair is missing/mismatched; if the vLLM family claims a win on a tie; if the TileLang family is not measured or its incumbent is not the v21 tournament; if the unseen family was previously used or enters selection/duel; if the test is only a template A/A; if v14-v21 evidence or the Wiki was edited. None was observed; the mctlass toolchain remains nondeterministic and that is recorded, not hidden.

