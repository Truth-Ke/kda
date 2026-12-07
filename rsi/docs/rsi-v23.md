# RSI v23 — retrieval-experience capture and an eighth-library unseen test

Status: plan written before implementation; the C500 result, evidence and
Keep/Revise/Reject decision are appended at the end.

v23 makes one major, reversible KDA change and continues the measured
campaign. The change makes the experience record enforce what the retrieval
checklist already promises: a stage that made a Wiki query must say what came
back. The continuous campaign reruns the eight v22 measured families as the
regression and adds a third kind of evidence for generalization: a test-only
unseen operator from an eighth library, `gpuBenchmark`, which no KDA
task/package/ledger/run has used.

## Scope

### 1. Retrieval-experience capture (the major KDA change)

The v22 `campaign-v22/experience.jsonl` contains campaign-stage entries such as
`{"stage":"campaign","wiki_query":["bsparse"],"pages_hit":[],"used":[],
"miss":[],"wrong":[]}`, while the mcoplib `run_003` entry records the actual
pages it hit and used. The record schema validates field types but accepts an
empty retrieval record for a stage that made a query, so the knowledge-reuse
signal is lost.

`scripts/campaign.py` gains one generic predicate,
`experience_retrieval_problems(record)`:

- a record whose `wiki_query` is empty (or absent) has no retrieval obligation
  and passes even with empty retrieval fields;
- a record with a non-empty `wiki_query` must have at least one non-empty
  `pages_hit`, `miss` or `wrong`;
- `used` must be a subset of `pages_hit` (a page cannot be used if it was not
  returned);
- the predicate names no operator, library, shape or chip.

`append_experience` calls the predicate, so both append paths are covered:
`kda.py run --experience/--campaign-ledger` and `kda.py campaign-log
experience`. `scripts/campaign_evidence.py` gains an `experience` check that
runs the same predicate over the live `experience.jsonl`, so a campaign with a
v22-style empty retrieval record fails after the fact. The record stays small;
there is no new workflow, operator branch or database.

`prompts/checklists/retrieval.md` states the required fields explicitly.

Tests (`tests/test_campaign.py`, `tests/test_campaign_evidence.py`):

- query with `pages_hit`/`used` passes; query with `miss` passes; query with
  `wrong` passes; a query with all-empty retrieval fails; `used` not a subset
  of `pages_hit` fails; no query with empty retrieval passes;
- the CLI `campaign-log experience` path rejects the empty record and accepts
  the mcoplib-style record;
- the campaign evidence rejects a v22-style empty campaign entry and accepts
  the mcoplib-style entry;
- the existing suite stays green.

### 2. Continuous optimization: the eight measured families

The v22 measured families and their v22 duels are the regression and the
baseline: mctlass dense GEMM, mcoplib fused-MoE gate, McFlashInfer block-sparse
offsets, TileOPs min-p mask, flashattn layer norm, vLLM silu-and-mul,
TileKernels batched transpose and TileLang top-k. Every family is rebuilt in a
fresh `metax-tasks/v23/` workspace and must reproduce its v22 frozen
source/binary lineage; each family reruns its same two arms with one
pre-registered duel pair. The frozen `arm-median-half-split` A/A estimator,
8 ABBA groups, 2.0 ms window floor and 3.0% threshold are reused; no gate is
widened and no tie is a win.

Tools: the v22 sampling policy is reused. Every clean build under ~30 s gets a
4/4 clean-pair determinism probe; mcoplib's ~250 s build gets its 4 pairs in an
early background window; a conflicting pair escalates to `nondeterministic`
with the `pre_post` retry policy, and the build guard's idle replay stays the
backstop. Every formal stage is preceded by an append-only freeze check.

### 3. Eighth-library unseen test: gpuBenchmark cross product

The seven prior unseen libraries are McFlashInfer, TileOPs, flashattn,
vLLM-MetaX, TileKernels-Metax, TileLang-Metax and mcTriton-Metax. The eighth
is `gpuBenchmark` at
`c036397faf50b02173820f4ceba61771c473c181`
(`benchmarks/Op/cross/main.cu`), a MetaX kernel-benchmark repository with no
prior KDA task, package, campaign ledger, run or duel; it is not in the seven
and not in the excluded set (mctlass, mcoplib, softmax, FlashMLA, cumprod,
rmsnorm, gemm).

- Baseline class `library-baseline`: the repository's `cross_kernel` work
  mapping, one thread per 3-vector, scalar loads/stores with stride 1, ported
  to a standalone CUDA-C++ runner with the same `out = x1 × x2` arithmetic.
- Candidate: a 128-bit vectorized mapping that processes four consecutive
  vectors per thread (three `float4` loads per array, four cross products,
  three `float4` stores), with a scalar tail for a non-multiple-of-four
  `numel`. Novel source; both arms compile into one binary and are selected by
  `--arm`.
- Correctness: an independent NumPy float32 reference computing each component
  as `a*b - c*d`; exact bit equality (the candidate performs the same scalar
  arithmetic per component, only the memory mapping changes), plus negatives
  (operand-swapped cross, component-swapped output, one element uncomputed,
  last row zeroed, sign-flipped component) and invariants (inputs unchanged,
  repeat calls bit-equal, numel=0 rejected, non-multiple-of-four tail correct).
- Workloads: `main` (2^20 vectors), `large` (2^24), `wide` (2^22, contiguous),
  `tall` (2^18), `odd` (1,000,001 vectors, tail path).
- Arm selection: a four-row float4 development arm and a two-row float2
  development arm are timed against the baseline in development. The float4
  arm is refuted (0.59-0.77x) and stays in the runner as a development arm;
  the float2 arm is the observed candidate (0.84-0.90x). The unseen test is a
  held-out observation, not a promotion hypothesis; a losing arm is recorded
  as such and is not evidence of transfer.
- Test-only: absent from measured workloads, selection and duels; runs only
  after `selection.json`. If the library, the port or the candidate cannot be
  built, the campaign records the blocker and stops without a generalization
  claim.

### 4. Campaign and evidence

Campaign `rsi-v23-continuous`: frozen manifest, checked preflight, clean-commit
freeze with tool hashes, candidate lineage, eight measured packages and one
eighth-library test. Two measured arms per family, `k_repeats=1`, one
pre-registered duel pair per family; the test package has none. Freeze check
before every formal stage, appended through the KDA ledger; test after
selection. Negative controls: the v22 retrieval-experience negatives (empty
query record, used-not-subset) plus the v22 freeze/preflight/lineage/
build-guard/determinism/evidence controls. The v22 evidence is not edited.

## C500 plan

| Role | Family/library | Package | Workspace | Device |
|---|---|---|---|---|
| measured | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v23/mctlass-dense-gemm` | 2 |
| measured | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v23/mcoplib-moe-gate` | 3 |
| measured | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v23/mcflashinfer-block-sparse-offsets` | 3 |
| measured | TileOPs min-p mask | `tileops-min-p-mask-v19` | `metax-tasks/v23/tileops-min-p-mask` | 4 |
| measured | flashattn layer norm | `flashattn-layer-norm-v19` | `metax-tasks/v23/flashattn-layer-norm` | 4 |
| measured | vLLM-MetaX silu-and-mul | `vllm-silu-and-mul-v20` | `metax-tasks/v23/vllm-silu-and-mul` | 5 |
| measured | TileKernels batched transpose | `tilekernels-batched-transpose-v21` | `metax-tasks/v23/tilekernels-batched-transpose` | 5 |
| measured | TileLang-Metax top-k | `tilelang-topk-v22` | `metax-tasks/v23/tilelang-topk` | 6 |
| test (unseen) | gpuBenchmark cross product | `gpubenchmark-cross-v23` | `metax-tasks/v23/gpubenchmark-cross` | 6, after selection |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, frozen 3.0% A/A threshold, shared burst, XCORE warm
  handshake, same source/build/binary/environment.
- Builds are serialized by the build guard; independent families may benchmark
  concurrently on distinct devices, each with its own clock handshake.
- Token accounting: per-stage tokens are not instrumented; the campaign total
  and each stage's attempts are recorded, stated as such.

## Tests

- `tests/test_campaign.py`: the five retrieval predicates and the
  `campaign-log experience` CLI rejection.
- `tests/test_campaign_evidence.py`: a v22-style empty campaign record fails
  the evidence check; the mcoplib-style record passes.
- The v22 suite (345 tests) stays green; the new count is reported.

## Generalization plan

The eight measured families are seen; they are not transfer evidence. The
gpuBenchmark cross product is an eighth, disjoint library family, hash-bound at
freeze, absent from selection/duel, and run only after selection. The unseen
test must produce a novel candidate source, correctness (positive matrix +
negatives + invariants), source/binary hashes, device and clock evidence, and
an in-process benchmark against the pinned baseline mapping. If no real unseen
task can be built or the candidate cannot pass correctness, record the blocker
and stop without a generalization claim.

## Keep/Revise/Reject

Keep if: the experience predicate rejects a queried stage with all-empty
retrieval and a `used` page that is not a `pages_hit`, accepts the mcoplib
positive case and a no-query record, both append paths enforce it, and the
campaign evidence rejects the v22 negative case; the v22 suite stays green;
all eight measured families reproduce their v22 lineage and rerun one
pre-registered duel pair each; the gpuBenchmark cross test is novel,
hash-bound, absent from selection/duels and produces a correct candidate with
a benchmark; and no operator branch, parallel framework or Wiki edit exists.

Falsifier: if the predicate accepts a queried stage with empty retrieval, if
`used` may contain a page that was not returned, if an append path bypasses the
check, or if campaign evidence passes the v22 negative case; if a measured
family does not reproduce its v22 lineage or its duel pair is missing or
mismatched; if the unseen family was previously used or enters selection/duel;
if the test result is only a template A/A; if v14-v22 evidence or the Wiki is
edited; then Revise or Reject v23.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14-v22 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the retrieval predicate, the append-path check and the evidence
   check; write the tests; run the full suite.
3. Create the v23 workspaces and the gpuBenchmark test package; run the
   determinism probes in the early background window.
4. Write the final manifest with the v22 lineage hashes, commit, preflight,
   freeze, and check the freeze.
5. Run the formal measured rounds and duels after the freeze; check the
   lineage and guard evidence; write selection; run the unseen test after
   selection.
6. Collect and check the campaign evidence; run the negative controls; write
   `docs/evidence/rsi-v23/`, the metax-eval campaign evidence and the Wiki
   handoff; append the result and the verdict here.

## C500 campaign result

The campaign was executed as `rsi-v23-continuous`: manifest
`752b9b36cb28cdd5aa7560e2ebcc5864d2eb18ed0ca6cd55a2848077f35716cf`, split
`4444cc2907ea832016e404cb6bfef04d12c8266c125b71bde9ace21a43e78f20`, preflight
`eb0ea52465e873218759c78862d80eda22c195c41f15ab5b389872d0d9d4ffab`, freeze
`e4564eb491b3001849767dd63d925233561ef0ab688f2735d3157da210618a7f`
(`2026-12-06T07:52:04.767939+00:00`), campaign code
`5261dd0bf6704cc7707f90b266ee0ae3be6f8a0f`, tool content
`39fc5009e38bc6f7eafcc6bff13ca3347086287a27297a69aae46a71443c26de`, Wiki
working tree `639db7fd4daf4272faee66173cb46191e4f65137` plus 81 uncommitted
paths (`wiki-state.json`). The unit suite is green (348 tests: the 345 v22
tests plus the three new retrieval tests). `verification.json` has 23 checks
and 20 negative controls; `campaign-evidence` passes with 89 append-only
freeze-check entries and 89 unique per-attempt files.

### Retrieval-experience capture

The shared predicate `experience_retrieval_problems` rejects a queried stage
whose `pages_hit`, `miss` and `wrong` are all empty, and a `used` page that is
not in `pages_hit`; a record with no query passes. Both append paths
(`kda.py run --campaign-ledger` and `campaign-log experience`) and the live
`campaign-evidence` check use it. Run against the real v22 ledger, it rejects
the five empty-retrieval entries (bsparse, flashattn and the other campaign
stages) and accepts the mcoplib `run_003` entry with three returned and three
used pages. The v23 experience ledger was written through the same append path
and passes the per-record predicate; `campaign-evidence` reports
`checks.experience.passed: true`. The two append negatives and the
used-not-returned negative are first-class controls in `verification.json`.

The rule also caught the harness itself: the first v23 verifier draft wrote
short family keys against the query-regression's full operator-family names,
so its campaign entries had a query with no retrieval fields and
`append_experience` refused them. The fix was to key the records by the
contract's `operator_family`; no rule was relaxed. That is the concrete value
of enforcing the checklist rather than documenting it.

### Toolchain determinism sampling

Nine probe records were collected. Eight toolchains are deterministic at 4/4
clean pairs (`confidence: sampled`): flashattn, gpubenchmark-cross,
mcflashinfer, mcoplib, tilekernels, tilelang, tileops and vllm. mctlass is
nondeterministic: pair 1 equal (`326904b2...`), pair 2 split
(`326904b2...` vs `f8c1681d...`), so it escalated at 2/8 with the declared
`{max_attempts: 16, identity_check: pre_post}` retry policy. The formal
campaign then had to retry the mctlass arms: `run_001` reproduced on attempt 2
of the clean pass, and `run_002` needed 16 attempts in the first clean
invocation plus 9 in the retry (`5c68bfac...`), which is why the freeze-check
ledger has 25 `mctlass-dense-gemm-run_002-build` attempts. Every build kept
its pre/post identity check; no lineage target was changed.

### Measured families and campaign duels

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | +30.85% | candidate |
| mcoplib | run_005 | 2 | 0 | +5.45% | candidate |
| bsparse | run_003 | 5 | 0 | +27.85% | candidate |
| minp | run_006 | 1 | 0 | +14.48% | candidate |
| flashattn | run_007 | 0 | 0 | -0.53% | incumbent |
| vllm | run_008 | 0 | 0 | -0.48% | incumbent |
| transpose | run_009 | 5 | 0 | +5.18% | candidate |
| tilelang | run_010 | 3 | 0 | +45.29% | candidate |

All eight families reproduced their v22 frozen lineage (16 lineage records
checked against the formal build manifests); the frozen
`arm-median-half-split` A/A estimator and 3.0% threshold were reused, with
one pre-registered duel pair per family. TileLang top-k keeps the v21
tournament as the incumbent and the shape-adaptive challenger wins the duel:
per workload main +57.12%, large -0.08%, wide -0.04%, tall +82.90%,
batch_large +86.55%. vLLM silu-and-mul reruns the v20 flat vector-grid
incumbent against the narrow-block challenger: 0 wins / 0 regressions at
-0.48% (main -0.16%, hidden2048 -0.84%, hidden4096 -0.07%, fp32 -1.08%,
short -0.56%) and keeps the incumbent; no win is claimed on the tie. The
first clean invocation's bsparse benchmark A/A failure from the earlier
campaign directory is not part of this campaign; the accepted round passed
the gate without retry.

### Eighth-library unseen test: gpuBenchmark cross product

gpuBenchmark at `c036397faf50b02173820f4ceba61771c473c181`
(`benchmarks/Op/cross/main.cu`) is the eighth library; no prior KDA task,
package, ledger, run or duel uses it. The baseline is the library's
one-row-per-thread cross3 grid-stride mapping; the candidate is a two-row
per-thread float2 mapping. A four-row float4 development arm was refuted
(0.59-0.77x) and stays in the runner as a development arm, not the candidate.
Correctness is exact bit equality against an independent NumPy float32
reference: 10 workloads, 5 negatives (operand swap, component swap,
uncomputed element, zeroed last row, sign flip) and 4 invariants (inputs
unchanged, repeat bit-equal, numel=0 rejected, odd tail exact).

The formal test ran only after `selection.json`: correctness pass `true`,
10 workloads, 5 negatives, 4 invariants. The benchmark is main 0.901x
(A/A 0.296%), large 0.844x (0.523%), wide 0.864x (0.270%), tall 0.889x
(0.288%), odd 0.898x (0.496%). The test is absent from the measured
workloads, selection and duels. The result is an observed negative transfer:
the 3-float row stream is already bandwidth-saturated by the library mapping,
and both wider mappings lose throughput.

### Verification, failed attempts and handoff

`verification.json` passed with 23 checks and 20 negative controls, covering
the freeze/preflight/lineage bindings, the 16 lineage guards with their
determinism bindings, the eight duels, the selection and test-decision
lineage, the exact test workload set, the test-after-selection order, the
nine workspace boundaries, the formal-stage campaign ids, the experiment
ledger, the retrieval-experience predicate and its two negatives, and the
append-only freeze-check controls. Three failed attempts are preserved and
marked non-positive: the scheduling collision between the first formal
invocation and the mcoplib determinism probe (the build guard refused the
mctlass build), the dirty-checkout run rejected because `docs/rsi-v23.md` was
edited after its freeze (`failed-attempts-v23/dirty-checkout-run/`), and the
mctlass rebuild attempts that did not yet hit the frozen binary. The
dirty-checkout run is not evidence; the clean re-run has its own manifest,
preflight and freeze. mcTracer and mcProfiler were not rerun; no profiler or
hardware-counter claim is made. Per-stage agent tokens are not instrumented;
`token-usage.json` records the stage attempts.

The Wiki handoff is outside the Wiki: `wiki_candidates.jsonl` has three
scoped candidates (retrieval evidence required; cross-product row-stream
vectorization refuted; toolchain sampling reproduces), `query-regression.jsonl`
has ten queries including the new gpuBenchmark family and the
retrieval-evidence query, and `WIKI_ISSUES.md` records the persisting
block-sparse and flashattn misses, the missing retrieval/experience page and
the gpuBenchmark knowledge gap. The issues are appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.

### Verdict and falsifier

**Keep the KDA change.** The retrieval predicate is shared by both append
paths and the live evidence check; it rejects the real v22 empty records and
accepts the mcoplib positive case; the suite covers all six required cases;
the v23 campaign ledger passes it after the fact.

**Keep the eight measured families and the pre-registered duels.** Every
family reproduced its v22 lineage; the TileLang adaptive challenger wins;
vLLM keeps its incumbent on a 0/0 tie; no gate was widened and no tie is a
win.

**Observed for the eighth-library test.** The gpuBenchmark cross candidate is
novel, correct, hash-bound and runs only after selection. It is slower than
the library baseline (0.844-0.901x), so the test is a negative transfer
observation, not a promotion and not a generalization claim.

Falsifier: if the predicate accepts a queried stage with empty retrieval, if
`used` may contain a page that was not returned, if an append path bypasses
the check, or if campaign evidence passes the v22 negative case; if a measured
family does not reproduce its v22 lineage or its duel pair is missing or
mismatched; if the unseen family was previously used or enters selection/duel;
if the test result is only a template A/A; if v14-v22 evidence or the Wiki is
edited. None was observed; the mctlass toolchain remains nondeterministic and
that is recorded, not hidden.

### Cleanup blocker

The brief's standing rule is to delete the previous operator-task material
after the v23 copies are verified and the v22 evidence is committed. The v23
lineage verification passed (16/16 records) and the v22 evidence is committed
at `796049a`, so the precondition is met, but the environment's permission
system refused `rm -rf metax-tasks/v22` as irreversible local destruction of
pre-existing out-of-repo data. The deletion was not worked around. The v22
workspaces remain under `metax-tasks/v22/`; the v23 workspaces and campaign
evidence do not depend on them (the v23 preflight record is the snapshot
taken when they existed, exactly as v22's preflight used the v21 workspaces).
