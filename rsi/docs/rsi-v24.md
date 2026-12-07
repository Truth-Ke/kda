# RSI v24 — transfer diagnosis for unseen tests and a ninth-library test

Status: plan written before implementation; the C500 result, evidence and
Keep/Revise/Reject decision are appended at the end.

v24 makes one major, reversible KDA change and continues the measured
campaign. The change closes the v23 diagnosis gap: a held-out test result now
must carry a small, grounded `transfer_diagnosis` record, and the test
decision and live campaign-evidence checks reject a result without one. The
continuous campaign reruns the eight v23 measured families as the regression
and adds a ninth-library test-only operator, `maca-samples` vector add, which
no KDA task/package/ledger/run has used.

## Scope

### 1. Transfer diagnosis for the unseen test (the major KDA change)

The v23 `campaign-v23/test-decision.json` records the gpuBenchmark cross
result with a bare `interpretation` string and the doc records
"0.844-0.901x, a negative transfer observation". There is no diagnosis of why
the candidate is slower, which technique or template is missing, or what
experiment should come next. A bare `Observed` on a negative transfer is the
diagnosis gap.

`scripts/campaign.py` gains one generic predicate,
`transfer_diagnosis_problems(contract, decision)`. It reads only the frozen
contract's declared test family/workloads and the decision; it names no
operator, library, shape or chip. A test decision must carry a
`transfer_diagnosis` object with:

- `family`: one of the contract's test families;
- `candidate` and `baseline`: non-empty identifiers;
- `workloads`: exactly the declared test workloads, each with positive
  `baseline_ms`, `candidate_ms` and a `delta_pct` that equals
  `(baseline_ms - candidate_ms) / baseline_ms * 100` (positive means the
  candidate is faster);
- `likely_cause` and `missing_technique`: non-empty statements;
- `evidence_refs`: at least one `{kind, ref}` with `kind` in
  `wiki_page`, `wiki_technique` or `raw_benchmark`; at least one ref must be
  the test's own `raw_benchmark`, so the per-workload deltas are grounded in
  a measured artifact rather than an invented roofline;
- `next_experiment`: `{candidate_cause, change, distinguishing_result}`, all
  non-empty.

`check_test_decision` calls the predicate, so the test-decision path rejects
a decision without a diagnosis. `scripts/campaign_evidence.py` calls the same
predicate and additionally grounds the record in the live directory:

- every `raw_benchmark` ref must be an existing KDA benchmark document whose
  `valid` is true, whose `run_id` matches the test package's run, and whose
  per-workload medians reproduce the diagnosis; a missing file, a different
  run or a mismatched delta fails;
- every `wiki_page` / `wiki_technique` ref must appear in the live
  `experience.jsonl` `pages_hit` or `used` set, so a cited page is one the
  campaign actually retrieved.

The record stays small and lives inside `test-decision.json`; there is no new
workflow, record file, operator branch or database.

`prompts/checklists/diagnosis.md` states the required fields for the unseen
test explicitly; no workflow is rewritten.

Tests (`tests/test_campaign.py`, `tests/test_campaign_evidence.py`):

- a complete diagnosis passes; missing diagnosis fails; empty/missing
  evidence refs fail; a diagnosis with a next experiment passes; a
  raw_benchmark-only diagnosis passes the predicate; a wrong delta fails;
- the real v23 `docs/evidence/rsi-v23/test-decision.json` is rejected as the
  negative case;
- the live evidence check rejects a missing diagnosis, an empty ref list, a
  raw_benchmark path that does not exist, a benchmark delta mismatch and a
  Wiki ref that the experience ledger never returned; it accepts the
  grounded positive;
- the existing 348 tests stay green (fixtures are updated only to carry the
  now-required diagnosis).

### 2. Continuous optimization: the eight measured families

The v23 measured families, challengers/incumbents and pre-registered duels
are the regression and the baseline: mctlass dense GEMM, mcoplib fused-MoE
gate, McFlashInfer block-sparse offsets, TileOPs min-p mask, flashattn layer
norm, vLLM silu-and-mul, TileKernels batched transpose and TileLang top-k.
Every family is rebuilt in a fresh `metax-tasks/v24/` workspace copied from
its v23 workspace and must reproduce its v23 frozen source/binary lineage;
each family reruns its same two arms with one pre-registered duel pair. The
frozen `arm-median-half-split` A/A estimator, 8 ABBA groups, 2.0 ms window
floor and 3.0% threshold are reused; no gate is widened and no tie is a win.

Tools: the v23 sampling policy is reused. Every clean build gets a 4/4
clean-pair determinism probe; mcoplib's ~250 s build is sampled in an early
background window; a conflicting pair escalates to `nondeterministic` with
the `pre_post` retry policy, and the build guard's idle replay stays the
backstop. Every formal stage is preceded by an append-only freeze check.

### 3. Ninth-library unseen test: maca-samples vector add

The eight prior unseen libraries are McFlashInfer, TileOPs, flashattn,
vLLM-MetaX, TileKernels-Metax, TileLang-Metax, mcTriton-Metax and
gpuBenchmark. The ninth is `maca-samples` at
`e6de14cc4d9248768d066a1475450ed7705fd766`
(`0_Introduction/vectorAdd/vectorAdd.cpp`), the MetaX reference-implementation
repository; it is not one of the eight and not in the excluded set (mctlass,
mcoplib, softmax, FlashMLA, cumprod, rmsnorm, gemm), and no prior KDA task,
package, campaign ledger, run or duel uses it.

- Baseline class `library-baseline`: the sample's one-element-per-thread
  `C[i] = A[i] + B[i] + 0.0f` mapping, ported to a standalone CUDA-C++ runner
  with the same arithmetic.
- Candidate: a 128-bit vectorized mapping that processes four consecutive
  elements per thread (`float4` loads and stores, grid-stride) with a scalar
  tail for a non-multiple-of-four `numel`. Novel source; both arms compile
  into one binary and are selected by `--arm`.
- Correctness: an independent NumPy float32 reference computing
  `np.float32(a + b)`; exact bit equality (the candidate performs the same
  scalar adds, only the memory mapping changes), five negatives (first element
  uncomputed, last element zeroed, sign-flipped output, shifted output,
  one-ulp perturbation) and four invariants (inputs unchanged, repeat calls
  bit-equal, numel=0 rejected, odd-numel tail correct).
- Workloads: `main` (2^20 elements), `large` (2^24), `wide` (2^22), `tall`
  (2^18), `odd` (1,000,001, tail path).
- Test-only: absent from measured workloads, selection and duels; runs only
  after `selection.json`. If the library, the port or the candidate cannot be
  built, the campaign records the blocker and stops without a generalization
  claim.
- The test result carries the transfer diagnosis: the per-workload deltas
  from the formal benchmark, a grounded likely cause and missing technique
  citing the test benchmark and retrieved Wiki pages, and a concrete next
  experiment.

### 4. Campaign and evidence

Campaign `rsi-v24-continuous`: frozen manifest, checked preflight,
clean-commit freeze with tool hashes, candidate lineage, eight measured
packages and one ninth-library test. Two measured arms per family,
`k_repeats=1`, one pre-registered duel pair per family; the test package has
none. Freeze check before every formal stage, appended through the KDA
ledger; test after selection. Negative controls: the v23 freeze/preflight/
lineage/build-guard/determinism/retrieval-experience/evidence controls plus
the new transfer-diagnosis negatives (missing diagnosis, empty refs, missing
benchmark file, mismatched delta, unreturned Wiki ref). The v23 evidence is
not edited.

## C500 plan

| Role | Family/library | Package | Workspace | Device |
|---|---|---|---|---|
| measured | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v24/mctlass-dense-gemm` | 2 |
| measured | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v24/mcoplib-moe-gate` | 3 |
| measured | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v24/mcflashinfer-block-sparse-offsets` | 3 |
| measured | TileOPs min-p mask | `tileops-min-p-mask-v19` | `metax-tasks/v24/tileops-min-p-mask` | 4 |
| measured | flashattn layer norm | `flashattn-layer-norm-v19` | `metax-tasks/v24/flashattn-layer-norm` | 4 |
| measured | vLLM-MetaX silu-and-mul | `vllm-silu-and-mul-v20` | `metax-tasks/v24/vllm-silu-and-mul` | 5 |
| measured | TileKernels batched transpose | `tilekernels-batched-transpose-v21` | `metax-tasks/v24/tilekernels-batched-transpose` | 5 |
| measured | TileLang-Metax top-k | `tilelang-topk-v22` | `metax-tasks/v24/tilelang-topk` | 6 |
| test (unseen) | maca-samples vector add | `maca-samples-vector-add-v24` | `metax-tasks/v24/maca-samples-vector-add` | 6, after selection |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, frozen 3.0% A/A threshold, shared burst, XCORE warm
  handshake, same source/build/binary/environment.
- Builds are serialized by the build guard; independent families may benchmark
  concurrently on distinct devices, each with its own clock handshake.
- Token accounting: per-stage tokens are not instrumented; the campaign total
  and each stage's attempts are recorded, stated as such.

## Tests

- `tests/test_campaign.py`: the transfer-diagnosis predicate cases, the v23
  test-decision negative, and the updated `check_test_decision` cases.
- `tests/test_campaign_evidence.py`: the live diagnosis check positives and
  negatives, and the existing evidence controls.
- The v23 suite (348 tests) stays green; the new count is reported.

## Generalization plan

The eight measured families are seen; they are not transfer evidence. The
maca-samples vector add is a ninth, disjoint library family, hash-bound at
freeze, absent from selection/duel, and run only after selection. The unseen
test must produce a novel candidate source, correctness (positive matrix +
negatives + invariants), source/binary hashes, device and clock evidence, an
in-process benchmark against the pinned baseline mapping, and a grounded
transfer diagnosis. If no real unseen task can be built or the candidate
cannot pass correctness, record the blocker and stop without a generalization
claim.

## Keep/Revise/Reject

Keep if: the transfer-diagnosis predicate rejects a test decision without a
diagnosis, with empty/missing evidence refs, with a non-benchmark grounding or
with a delta that its raw benchmark does not reproduce; accepts a complete
record with a next experiment; the live campaign evidence rejects the real
v23 test-decision negative and a raw benchmark / Wiki ref that the live
evidence does not contain; the v23 suite stays green; all eight measured
families reproduce their v23 lineage and rerun one pre-registered duel pair
each; the maca-samples vector-add test is novel, hash-bound, absent from
selection/duels and produces a correct candidate with a benchmark and a
grounded transfer diagnosis; and no operator branch, parallel framework or
Wiki edit exists.

Falsifier: if a test decision without a diagnosis passes, if empty evidence
refs pass, if a raw_benchmark ref that does not exist or does not reproduce
the deltas passes, if a Wiki ref the campaign never returned passes, if an
append/evidence path bypasses the check, or if the live evidence passes the
v23 negative; if a measured family does not reproduce its v23 lineage or its
duel pair is missing or mismatched; if the unseen family was previously used
or enters selection/duel; if the test result is only a template A/A; if v14-v23
evidence or the Wiki is edited; then Revise or Reject v24.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14-v23 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the transfer-diagnosis predicate, the test-decision hook and the
   live evidence grounding; write the tests; run the full suite.
3. Copy the v23 workspaces to `metax-tasks/v24/`; create the maca-samples
   vector-add task workspace and evaluator package; run the determinism
   probes in the early background window.
4. Write the final manifest with the v23 lineage hashes, commit, preflight,
   freeze, and check the freeze.
5. Run the formal measured rounds and duels after the freeze; check the
   lineage and guard evidence; write selection; run the unseen test after
   selection.
6. Write the grounded transfer diagnosis, collect and check the campaign
   evidence, run the negative controls; write `docs/evidence/rsi-v24/`, the
   metax-eval campaign evidence and the Wiki handoff; append the result and
   the verdict here.

## Result (2026-12-07)

The formal campaign completed at KDA `64d85c4` and Wiki `639db7f` (81 dirty
paths). The eight measured families reproduced their v23 lineage and one
pre-registered duel each:

| family | duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | +30.90% | candidate |
| mcoplib | run_005 | 2 | 0 | +5.55% | candidate |
| bsparse | run_003 | 5 | 0 | +27.97% | candidate |
| minp | run_006 | 1 | 0 | +14.70% | candidate |
| flashattn | run_007 | 0 | 0 | -0.48% | incumbent |
| vllm | run_008 | 0 | 0 | -0.37% | incumbent |
| transpose | run_009 | 5 | 0 | +5.31% | candidate |
| tilelang | run_010 | 3 | 0 | +45.34% | candidate |

The ninth-library unseen test (maca-samples vector add, source
`e6de14cc4d9248768d066a1475450ed7705fd766`) produced a novel `vec4`
candidate: correctness passed with 10 exact workloads, 5 negatives and 4
invariants; formal speedups were main 1.218x, large 1.502x, wide 1.375x, tall
1.066x, odd 1.224x with per-workload A/A 0.22-0.50%. The test ran after
selection, was absent from every duel, and carries a grounded transfer
diagnosis (raw benchmark `run_001/benchmark.json`, four returned Wiki pages,
next experiment two-float4).

Evidence: `verification.json` passed 24 checks and 27 negative controls;
`campaign-evidence` passed; the frozen checkout's suite passed 363 tests; the
freeze-check ledger has 61 append-only entries
with 61 unique per-attempt files; eight toolchains reached 4/4 equal clean
pairs and mctlass escalated a conflict to `nondeterministic` with the declared
retry policy. The repository copy is `rsi/evidence/rsi-v24/` (the v24-era copy
was `docs/evidence/rsi-v24/` before the v25/v26 refactor). The live check ran
against a temporary checkout of `64d85c4`; recreate it with
`git worktree add --detach /tmp/kda-v24 64d85c4` to re-run.

**Verdict: Keep.** Every Keep condition holds: the predicate rejects the v23
negative, empty refs, non-benchmark grounding and a non-reproducing delta, and
accepts the complete record; the live evidence rejects a missing or unreturned
Wiki ref; all measured families reproduce their lineage and duel; the unseen
family is novel, hash-bound, absent from selection/duels and correct; and no
operator branch, parallel framework or Wiki edit was introduced.
