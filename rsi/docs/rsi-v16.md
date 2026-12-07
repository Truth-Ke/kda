# RSI v16 — diagnosis-to-experiment binding, continuous optimization, and a new unseen test

Status: planned on branch `rsi/v16` from `rsi/v15` at `88a3ff3`. This
document was written before implementation; the result is appended only after
the C500 evidence exists.

v16 makes one major, reversible KDA change: a diagnosis is no longer a list of
suggested experiments. An experiment record binds each diagnosis to a real
attempt, raw evidence and an outcome (`supported|refuted|inconclusive`), and a
checker rejects records that cannot be traced to observed data. The evaluation
uses that loop on the v15 large-batch regression, then continues the measured
family and adds a new unseen test family.

## Scope

### 1. Experiment ledger (the major change)

`scripts/experiment_ledger.py` (new deep module) defines and checks a
JSONL ledger of experiments attached to diagnoses:

```json
{
  "diagnosis_id": "bs-largeregression-2026-12-06",
  "experiment_id": "chunk-sweep",
  "candidate_cause": "block scheduling overhead",
  "distinguishes": "if fewer chunks remove the B=32 regression, the split's extra blocks are the cost",
  "attempt_ref": "/abs/runs/exp_chunks/experiment_log/attempt-001",
  "run_ref": "/abs/runs/exp_chunks",
  "outcome": "supported",
  "evidence_refs": [{"path": "/abs/raw/chunk_sweep.json", "sha256": "...", "what": "device-event medians per chunk count"}],
  "scope": {"operator": "...", "workload": "large", "device": "1"}
}
```

Checker rules:

- Required fields: `diagnosis_id`, `experiment_id`, `candidate_cause`,
  `distinguishes`, `outcome`, `evidence_refs`, `scope`.
- `attempt_ref` and `run_ref` are optional individually, but at least one must
  exist. An `attempt_ref` must be a KDA attempt directory (it contains
  `attempts.jsonl` or `command.json`); a `run_ref` must be an existing run
  directory. A path outside the workspace is allowed; the ledger lives with
  the campaign.
- `outcome` is one of `supported|refuted|inconclusive`; an outcome is rejected
  without at least one existing evidence file. A `supported`/`refuted` outcome
  without a referenced numeric/raw artifact is rejected.
- `evidence_refs` entries name an existing file and a `what`; a declared
  `sha256` is verified. Raw profile output is never rewritten.
- `experiment_id` is unique in the ledger; `candidate_cause` is unique per
  `diagnosis_id`. Cause names are free text, not an operator enum.
- The module has no operator, library, shape or tolerance branch. The
  block-sparse facts live in the task workspace; the ledger is generic.

`kda.py check-experiments --experiments FILE [--diagnosis FILE] [--output FILE]`
validates a ledger and exits nonzero on any problem. The task workspace
`STATUS.md` and the campaign `experience.jsonl` record the outcomes; the
workspace `docs/draft.md` links each outcome to the candidate it produced.

`tests/test_experiment_ledger.py` covers a valid ledger, every missing field,
an unknown outcome, an outcome without evidence, a missing attempt/run
reference, a non-KDA attempt directory, a missing evidence file, a bad hash,
duplicate experiment ids, duplicate causes within one diagnosis, a second
diagnosis with the same cause (allowed), and the CLI exit codes.

### 2. Continuous optimization on the now-seen family

`mcflashinfer-block-sparse-offsets` becomes a v16 measured family with the v15
candidate as incumbent:

- Incumbent: v15 `candidate_001` `split_position_chunks` (eight chunks per
  batch, 256-thread blocks) from `metax-tasks/v15/.../runs/run_001`.
- Experiments on the v15 `large` (B=32) regression, all with raw artifacts:
  1. chunk sweep `chunks_per_batch=1,2,4,8` on `main` (B=8) and `large`
     (B=32) at one shared burst;
  2. occupancy comparison: the same total positions at B=8 and B=32, checking
     whether the split gain disappears once the baseline fills the SM count;
  3. memory bandwidth: a measured streaming-copy peak in the same process
     versus the operator's effective bandwidth (the mcProfiler binary is not
     installed; that attempt is recorded as `inconclusive`, never as data).
- The challenger (`candidate_002`) is designed from the recorded outcomes. If
  the chunk sweep shows the extra blocks cost time at B=32 while helping
  B=8, the challenger is an occupancy-adaptive chunk count
  (`chunks = clamp(ceil(SMs / batch), 1, 8)`), not a shape-specific branch:
  the rule uses device SM count and batch size, both runtime facts.
- Package `mcflashinfer-block-sparse-offsets-v16` reuses the v15 evaluator
  (reference, validate, make_benchmark) unchanged, adds the incumbent and
  challenger arms to the workspace runner, and adds a same-binary duel driver
  for the pre-registered pair. The v15 package, workspace and evidence are not
  edited.
- Runs: `run_001` incumbent, `run_002` challenger, `run_003` duel build and
  duel (both arms in one binary, one process). Selection compares the two
  correct candidates by the pre-registered guard-weighted paired log-speedup
  policy.

### 3. Measured regression

The frozen v14 evaluator packages `mctlass-dense-gemm-v14` and
`mcoplib-moe-gate-v14` are rerun under the v16 code, as v15 did: `run_001`
baseline, `run_002` candidate_001, `run_003` candidate_002, and one
pre-registered duel pair per family (`run_004` same-binary mctlass, `run_005`
two-module mcoplib). The packages are hash-bound in the v16 campaign manifest;
v14/v15 evidence is not edited.

### 4. New unseen test family

`mcflashinfer-append-paged-kv-cache` (prefill append path), pinned McFlashInfer
`4d23f89fab846c48f40dc096a90fcb2b3ea3e006`:

- `include/flashinfer/page.cuh` `AppendPagedKVCacheKernel` and `csrc/page.cu`
  host wrapper, ported to a standalone CUDA-C++ runner.
- Not the v15 block-sparse family; not in the excluded set (`mctlass`,
  `mcoplib`, `softmax`, `FlashMLA`, `cumprod`, `rmsnorm`, `gemm`); search
  finds no prior KDA workspace, package, campaign ledger or run for it. The
  v15 Wiki query regression is a retrieval observation, not a workspace.
- Baseline class `library-baseline`: the library's launch shape
  (`grid = min(occupancy, ceil(nnz/SMs)) * SMs`, block
  `(head_dim/vec, num_heads)`), one grid-stride loop over appended rows.
- Candidate: a novel flat work-item mapping over `(row, head, vector)` with an
  exact grid and one vector copy of K and V per work item; the candidate is
  new code, not a template copy.
- Correctness: independent NumPy reference writing both paged caches; exact
  bit equality (the operation copies 16-bit values, so tolerance is zero).
  Negatives: wrong page size, wrong position mapping, wrong page-index table,
  truncated row count. Invariants: inputs unchanged, repeat calls bit-equal.
- Workloads: `main` (nnz=4096, batch=64, H=8, D=128, page=16, fp16, HND),
  `scattered` (random positions/pages), `small` (nnz=64), `nhd` (NHD layout),
  and `bf16`.
- Test-only: never in measured workloads, selection or a duel; runs only
  after `selection.json`. A template-only A/A is not acceptable; if the
  package or candidate cannot be built, the campaign records the blocker and
  stops without a generalization claim.

## C500 plan

Campaign `rsi-v16-continuous`, frozen after development pretests.

| Role | Family/library | Package | Workspace | Device | Runs |
|---|---|---|---|---|---|
| measured (continuous) | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v16` | `metax-tasks/v16/mcflashinfer-block-sparse-offsets` | 1 | run_001 incumbent, run_002 challenger, run_003 duel |
| measured regression | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v16/mctlass-dense-gemm` | 2 | run_001..003, duel run_004 |
| measured regression | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v16/mcoplib-moe-gate` | 1 | run_001..003, duel run_005 |
| test (unseen) | McFlashInfer append-paged-KV | `mcflashinfer-append-paged-kv-v16` | `metax-tasks/v16/mcflashinfer-append-paged-kv` | 1, after selection | run_001 candidate + baseline |

- Measured workloads: mctlass 7 + mcoplib 5 + bsparse 5 = 17; two candidate
  arms per family, `k_repeats=1` gives 34 paired items (the documented
  alternative to v15's 24: the third measured family adds its 10).
- Every family has one pre-registered duel pair; the test package has none.
- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, 3.0% per-workload arm-median A/A threshold, shared
  burst, XCORE warm handshake, same source/build/binary/environment.
- The A/A estimator is the v14 pre-registered `arm-median-half-split` pilot
  (`46528f56...`) reused unchanged; the threshold is not widened.
- Freeze record before every formal stage; `run_dev*` pretests are non-formal.
- Test after selection; the test result is `Observed` at most.
- Experiment evidence lives in `campaign-v16/experiments.jsonl` and
  `experiments_check.json` plus the raw files in the workspace; the ledger
  uses absolute paths.

## Tests

- New: `tests/test_experiment_ledger.py` (schema, evidence binding, duplicate
  causes, real attempt/run reference, CLI).
- Existing v15 suite stays green (221 tests); report the new count.
- No operator branch is added to `campaign.py`, `duel_evidence.py`, `kda.py`,
  `paired_stats.py`, `profile_diagnosis.py` or `experiment_ledger.py`.

## Generalization plan

- Two measured regression families plus the now-seen block-sparse family are
  not transfer evidence. The unseen append-paged-KV family is a third,
  disjoint library family, hash-bound at freeze, absent from selection/duel.
- The unseen test must produce a novel candidate source, correctness
  (positive matrix + negatives + invariants), source/binary hashes,
  device/clock evidence and an in-process benchmark against the pinned
  baseline.
- If no real unseen task can be built or the candidate cannot pass
  correctness, record the blocker and stop without a generalization claim.

## Keep/Revise/Reject

Keep if: the experiment checker binds every experiment to a real KDA
attempt/run and existing raw evidence, rejects outcomes without observed data,
duplicate causes, missing references and operator/library branches; the v15
suite is still green; the experiment outcomes are recorded on the v15 large
regression with raw artifacts and drive `candidate_002`; the v16 campaign is
frozen before every formal stage and reuses the v14/v15 freeze/duel/split
mechanism; all measured families are rerun with one duel pair each and 34
paired items; the unseen append-paged-KV family is established, hash-bound,
absent from selection/duels, and produces a novel correct candidate with a
benchmark; and no operator branch, parallel framework, Skill tree, MCTS/RL
default or Wiki edit exists.

Falsifier: if the experiment checker accepts an experiment without a real
attempt/evidence reference, an outcome without observed data, a duplicate
cause or an operator/library branch; if a formal stage precedes the freeze or
a bound file changes after it; if a measured family is not rerun or a duel
pair is missing/mismatched; if the block-sparse challenger is not derived from
the recorded experiment outcome; if the unseen family was previously used or
enters selection/duel; if the test result is only a template A/A; if v14/v15
evidence or the Wiki is edited; then Revise or Reject v16.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no copying NCU metric names or thresholds without
MACA evidence; no editing v14/v15 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement `experiment_ledger.py`, the `check-experiments` CLI and tests;
   run the full suite.
3. Create the v16 measured bsparse package/workspace, run the three
   experiments with raw artifacts, record the checked ledger, and design the
   challenger from the outcomes.
4. Create the v16 regression workspaces and the unseen append-paged-KV
   package/workspace/evaluator; run development pretests only.
5. Freeze the v16 campaign; run the measured rounds and duels; write
   selection; run the unseen test after selection.
6. Verify freeze hashes, package hashes, split, paired items, duel pairs,
   ledgers, experiment evidence and negative controls; write
   `docs/evidence/rsi-v16/`, the metax-eval campaign evidence and the Wiki
   handoff; append the result and the verdict here.

## C500 campaign result

The campaign was executed as `rsi-v16-continuous-2`: manifest
`90f3f31b49f74384efb42f527a74d426025e253d767554657e62fe2387bc196e`, split
`566d297adb57faf2742f9cc8e70e106e16380fcc952c20f037ac1733d655c8b8`, freeze
record `59e2b59c0d4f5c2d160470025b1c495cd282c6763ec71c5431ba0037c20dc338`,
campaign code `803c850` (238 unit tests), Wiki commit `a7322923`.

The first freeze (`rsi-v16-continuous`, manifest `f48d488d…`, freeze
`59c84888…`) omitted the block-sparse package's validation extras from the
campaign entry. The validate checker correctly rejected the four edge
correctness shapes, so that freeze is recorded as superseded under
`campaign-v16/superseded-freeze1/`; its declared artifacts remain in the KDA
attempt archives. Every formal stage was rerun under the new freeze. This is
a harness-configuration finding (`issues.jsonl: v16-freeze-missing-extras`),
not a kernel failure.

### Experiment loop

The checked ledger `campaign-v16/experiments.jsonl` (check:
`experiments_check.json`) records four experiments, all `refuted` under the
declared criteria:

| Experiment | Cause | Observed |
|---|---|---|
| boost-clock chunk sweep | block scheduling overhead | split8 fastest on main (0.00936 ms) and large (0.00928 ms) |
| boost-clock batch sweep | SM occupancy | 2.36x at B=4, 1.58x at B=8, 1.02x/0.89x/0.92x at B=16/32/64 |
| streaming-copy comparison | memory bandwidth saturation | operator 57.5 GB/s = 8.6% of the 667.0 GB/s streaming peak |
| incremental q/r kernel | per-element integer division | large 1.007x; main 1.057x, mixed 1.030x, block24 1.029x, batch1 1.163x |

The first chunk sweep ran in the idle clock class and concluded that fewer
chunks were better on large; the boost-clock rerun inverted that verdict. The
cold attempt is preserved as
`runs/run_dev_exp1/experiments_cold_clock/` and marked non-positive
(`issues.jsonl: v16-cold-clock-sweep`). The challenger is the arithmetic
kernel from the fourth experiment's per-workload gains, not a reinterpretation
of a refuted hypothesis.

### Measured families and campaign duels

| Family | run_001 | run_002 | run_003 | Selection | Campaign duel |
|---|---|---|---|---|---|
| mctlass | 1.0000x | candidate_001 1.7896x | candidate_002 1.1389x | candidate_001 | 6 wins / 0 regressions, weighted +37.77%, same-binary strict passes |
| mcoplib | 1.0000x | candidate_001 0.9979x | candidate_002 1.1097x | candidate_002 | 2 wins / 0 regressions, weighted +5.66%, two modules; strict gate rejects as expected |
| bsparse | incumbent 1.5964x | challenger 1.7055x | duel build | candidate_002 | 3 wins / 0 regressions, weighted +4.52%, same-binary strict passes |

The measured arms are two per family, `k_repeats=1`, for 34 paired items
(17 measured workloads x 2). The pooled paired log-speedup is 1.3083
[1.1753, 1.4563] with mean measured A/A 0.355%; this is descriptive, mixes
families and is not a promotion claim. The per-family paired CIs are mctlass
1.4760 [1.3623, 1.5991], mcoplib 1.0208 [0.9878, 1.0550] and bsparse 1.4162
[0.9939, 2.0179]. The A/A estimator and 3.0% threshold are the frozen v14
pilot values.

### Continuous optimization result

| Workload | Baseline ms | Incumbent ms | Challenger ms | Incumbent x | Challenger x |
|---|---|---|---|---|---|
| main | 0.01472 | 0.00922 | 0.00863 | 1.5964 | 1.7055 |
| large | 0.00806 | 0.00899 | 0.00886 | 0.8974 | 0.9055 |
| mixed | 0.00944 | 0.00909 | 0.00885 | 1.0379 | 1.0671 |
| block24 | 0.00817 | 0.00742 | 0.00719 | 1.1016 | 1.1190 |
| batch1 | 0.04513 | 0.01463 | 0.01244 | 3.0845 | 3.6191 |

`candidate_002` (`split_step_qr`, arm `stepped8`) is faster than the incumbent
on all five workloads and the same-binary duel confirms 3 wins, 0 regressions
and a +4.52% guard-weighted delta; the frozen policy selects it. The stated
target was to improve `large`: the challenger improves large by only 0.78%
against the incumbent (a tie under the 3.0% policy) and remains 0.9055x
against the pinned baseline. The v15 large regression is therefore **not
fixed**; it is slightly reduced relative to the incumbent. This is a partial
continuous-optimization result: the aggregate policy advances, the named
target does not.

### Unseen held-out family

`mcflashinfer-append-paged-kv` (McFlashInfer
`4d23f89fab846c48f40dc096a90fcb2b3ea3e006`, prefill append path). No prior
KDA workspace, package, campaign ledger or run uses the family; it is absent
from selection and every duel, and ran only after `selection.json`
(`test-decision.json`, `decisions.jsonl: test-v16-001`). The candidate
`flat_exact_grid` is a novel exact-grid work mapping; correctness passed on 9
workloads, 9 baseline-arm cases, 5 negatives and 3 invariants.

| Workload | Baseline ms | Candidate ms | Speedup | A/A (arm-median) |
|---|---|---|---|---|
| main | 0.03089 | 0.03132 | 0.986x | 0.164% |
| scattered | 0.03090 | 0.03118 | 0.991x | 0.426% |
| small | 0.00719 | 0.00578 | 1.245x | 0.746% |
| nhd | 0.03062 | 0.03118 | 0.982x | 0.155% |
| bf16 | 0.03095 | 0.03124 | 0.991x | 0.228% |

The held-out result is mixed: the candidate wins the small append case and is
0.98-0.99x on the four saturated cases, within or near the A/A band. It is an
`Observed` transfer result, not a promotion and not a selection input.

### Profiler diagnosis

mcTracer: `failed` with `returncode=124` (RPC endpoint timeout); mcProfiler:
`manual_required` (not installed). The checked diagnosis
`bs-largeregression-v16` cites measured mx-smi XCORE readings (1125 MHz boost
before and after the warm benchmark) and the three pre-registered experiment
artifacts; the experiment ledger records all four experiments and
`diagnosis_check.json` passes. No NCU metric name, invented roofline or
hardware-counter claim is present.

### Ledgers, freeze and controls

Every declared formal stage's latest ledger entry has exit code 0,
`agent_dirty=false` and the frozen manifest hash. The block-sparse ledger also
contains one stray formal entry from the empty-`DUEL_RUN` driver bug
(`run_id=duel_log`, exit 6); it is reported in `verification.json` under
`ledger.stray_formal` and recorded as `issues.jsonl: v16-duel-run-env`. The
declared run_003 duel was rerun after the driver fix and passes.

`verification.json` passes with no problems. It checks the freeze, package,
task and evaluator hashes, the split roles, 34 paired items, all three
campaign duels, the strict controls (mctlass and block-sparse same-binary pass;
the two-module mcoplib is rejected by `--check-duel` with exit 5), the
test-after-selection order, the exact test workload set, workspace boundaries,
ledger fields and the negative controls (freeze mismatch, split mismatch, test
workload in validation, test without selection, duel pair mismatch,
test-package duel pair). All negative controls were rejected.

### Wiki handoff

`campaign-v16/wiki_candidates.jsonl` has three scoped candidates (clock-state
confound, incremental quotient/remainder, diagnosis-to-outcome ledger).
`query-regression.jsonl` has six queries: 3 hit (append-paged-KV, mcoplib,
tileops), 2 wrong (block-sparse offsets, mctlass) and 1 miss (softmax). The
failures are in `campaign-v16/WIKI_ISSUES.md` and appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.

### Verdict and falsifier

**Keep the KDA change.** `experiment_ledger.py` binds every experiment to a
real KDA attempt/run and existing raw evidence, rejects outcomes without data,
duplicate ids/causes and bad hashes, and has no operator or library branch;
the v15 suite plus 17 new tests is green (238 tests). It was used on four real
experiments, including the cold-clock failure and the refuted outcomes.

**Revise the continuous-optimization target.** The challenger is correct,
selected by the frozen policy and improves four of five workloads, but the
v15 `large` regression against the pinned baseline persists (0.9055x). The
campaign records this as an unresolved target, not a fix.

**Observed for the unseen test.** The append-paged-KV candidate is novel and
correct, but its held-out benchmark is mixed; no generalization promotion is
claimed.

Caveats: the first freeze was superseded by a harness-configuration omission;
one stray formal ledger entry records the driver bug (reported, declared
stages clean); per-stage agent tokens are not instrumented (campaign total
only); the bsparse experiments reached 1000-1066 MHz boost while the formal
benchmark reached 1125 MHz, so the experiment ratios are not directly
comparable to the formal numbers, only their in-process ordering is.

Falsifier: if the experiment checker accepts an unbacked experiment or an
outcome without data; if a formal stage precedes the freeze; if a bound file
changed after the freeze; if a measured family was not rerun or a duel pair
mismatched; if the block-sparse challenger was not derived from the recorded
experiment evidence; if the unseen family entered selection or a duel; if the
test were only a template A/A; if v14/v15 evidence or the Wiki were edited;
then Revise or Reject v16.
