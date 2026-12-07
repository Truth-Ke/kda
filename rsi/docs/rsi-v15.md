# RSI v15 — canonical task contract, checked profiler diagnosis, and a real unseen optimization

Status: implemented on branch `rsi/v15` from `rsi/v14` at `7fdeef6`. The
scope/tests/C500/generalization plan below was committed at `6faae85` before
implementation; the v15 code is `4efaeb9` (221 unit tests), with a
post-campaign profile-summary fix at `9041ed4`; the C500 result is appended at
the end.

v15 makes one major, reversible KDA change: the long task prompt becomes a
**canonical task contract** with short checklists, and `kda.py profile` gains a
**checked MACA diagnosis record**. The evaluation is a real optimization task
on an operator family never used by KDA, not a template A/A observation. No
new evaluation repository, per-operator Skill tree, MCTS/RL default or 2x2
milestone is added.

## Scope

### 1. Canonical task contract (the major change)

`prompts/task-workspace.md` is the operator-facing contract. v15 reduces it to
the canonical form:

- Keep every evidence schema (`manifest.json`, `correctness.json`,
  `benchmark.json`, `candidates.jsonl`, `benchmark.csv`, `attempts.jsonl`,
  `environment.json`), every stage command and guard, and every freeze,
  benchmark and stop condition.
- Remove duplicated prose, including the platform-fact section that repeats
  `docs/metax-platform.md`; point to the platform document instead.
- Add five short checklists under `prompts/checklists/`: task modeling,
  retrieval, diagnosis, benchmark and recovery. The contract links each one.
- Keep the contract operator-neutral: no operator/library/shape branch, no
  per-operator skill tree, no second workflow.
- Add `tests/test_contract.py`: the canonical contract must still name the
  required evidence files, commands and gates; every checklist must exist and
  be linked; the contract and checklists must not name specific operator
  families (beyond the `language` field's allowed values).

The change is a documentation reduction plus a lint, but it owns the same
evidence contract the campaign depends on. It is reversible by restoring the
prompt; no runtime behavior changes.

### 2. Checked MACA profiler diagnosis

`scripts/profile_diagnosis.py` (new deep module) defines and checks a
diagnosis record. `kda.py profile --diagnosis FILE` validates it after the
profile attempt and writes `<output-dir>/diagnosis_check.json`; the record's
`check` path is part of the output. A standalone
`kda.py check-diagnosis --diagnosis FILE --profile-dir DIR` re-checks a record
outside a run.

Schema:

```json
{
  "tool": "mx-smi | mctracer | mxprof",
  "scope": {"operator": "...", "workload": "...", "device": "..."},
  "observed": [
    {"metric": "...", "value": 0.0, "unit": "...", "tool": "mx-smi",
     "artifact": "raw/<file>.json", "sha256": "..."}
  ],
  "hypothesis": "unverified statement",
  "evidence_refs": [{"path": "raw/<file>", "sha256": "...", "what": "..."}],
  "next_experiments": [
    {"experiment": "...", "candidate_cause": "...", "distinguishes": "..."}
  ]
}
```

Checker rules:

- `observed` is measured data only: each entry names the tool and an existing
  raw artifact inside the profile output directory (hash optional but checked
  when present). `estimated`/`derived`/`inferred` marks are rejected there.
- `hypothesis` is a non-empty string and is never mixed into `observed`.
- `next_experiments` is non-empty; each entry has one distinct
  `candidate_cause` and a `distinguishes` statement.
- `tool` is one of `mx-smi`, `mctracer`, `mxprof`. NCU namespaces
  (`sm__`, `dram__`, `lts__`, `l1tex__`, `gpu__`, `launch__`) are rejected as
  MACA observations; a roofline is accepted only with an explicit denominator
  and an existing raw artifact.
- Raw profiler output stays under the output directory; the checker never
  rewrites a raw file.

A real C500 profile run is recorded on the unseen test workspace: an mcTracer
attempt around the measured runner (status recorded exactly, including
`failed`/`unavailable`), `mx-smi` clock snapshots as raw evidence, and a
checked diagnosis whose `observed` metrics come from those raw files and the
declared benchmark JSON. A failure of mcTracer is recorded as a profiling
limitation, not as a kernel failure.

### 3. Truly unseen optimization task

The unseen family is **McFlashInfer block-sparse index offsets**
(`mcflashinfer-block-sparse-offsets`), from pinned McFlashInfer
`4d23f89fab846c48f40dc096a90fcb2b3ea3e006`
(`include/flashinfer/page.cuh` `BlockSparseIndicesToVectorSparseOffsetsKernel` +
`csrc/page.cu` host wrapper).

- It is not in the excluded set (`mctlass`, `mcoplib`, `softmax`, `FlashMLA`,
  `cumprod`, `rmsnorm`, `gemm`) and is not the v14 batch-decode family.
- Search: no `metax-tasks/` workspace, no v11-v14 package, campaign ledger or
  run names the family; the round-4 `paged-kv-gather`/`causal-prefill-attention`
  evidence is a different operator family.
- The task uses a pinned-source standalone CUDA-C++ port of the library kernel
  as the baseline (`library-baseline`) and requires a **novel candidate**, not
  a template A/A. The candidate splits each batch's position range across
  blocks and uses a flat vectorized scatter instead of one active block per
  batch. Correctness is exact integer equality against an independent host
  reference, with wrong-stride/wrong-block-size/truncation negatives.
- Test-only: the family never appears in the measured workloads, selection or
  a duel. The test stage runs only after the measured-family selection.

## C500 plan

Campaign `rsi-v15-generalization`, frozen after development pretests.

| Role | Family/library | Package/workspace | Device | Runs |
|---|---|---|---|---|
| measured regression | mctlass dense GEMM | `mctlass-dense-gemm-v14` / `metax-tasks/v15/mctlass-dense-gemm` | 2 | run_001 baseline, run_002 candidate_001, run_003 candidate_002, run_004 duel |
| measured regression | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` / `metax-tasks/v15/mcoplib-moe-gate` | 1 | run_001 baseline, run_002 candidate_001, run_003 candidate_002, run_005 duel |
| test (unseen) | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v15` / `metax-tasks/v15/mcflashinfer-block-sparse-offsets` | 1, after selection | run_001 candidate + baseline arms |

- The measured packages are the frozen v14 evaluator packages, rerun under the
  v15 KDA code and copied v15 workspaces. Their hashes are bound in the v15
  campaign manifest; the v14 manifest and evidence are untouched.
- Measured workloads: mctlass 7, mcoplib 5 (12 measured items); two candidate
  arms per family gives 24 paired items, `k_repeats=1`, MDE 3.0%.
- Duel pairs: mctlass run_001 vs run_002, duel run_004 (same-binary all-arm
  build); mcoplib run_001 vs run_003, duel run_005 (two modules in one
  process).
- The test workspace is built and its package/evaluator/task hashes frozen
  before the campaign freeze. A development baseline and candidate run
  (`run_dev*`) calibrate and prove the harness; the formal test run is
  `run_001` under the frozen package.
- The benchmark uses the KDA ABBA protocol with a declared 3.0% A/A threshold,
  2.0 ms window floor, shared burst per workload and the XCORE warm handshake.
  The test family's candidate-vs-baseline measurement is a held-out
  observation; it is not a promotion and not a selection input.
- Profile/diagnosis evidence for the test run is written under
  `runs/run_001/profile/` with the raw artifacts, `profile.json`,
  `diagnosis.json` and `diagnosis_check.json`.

## Tests

- Contract lint: required evidence fields/commands/gates; checklist presence
  and links; operator-neutrality.
- Diagnosis schema: valid record; missing/empty fields; observed without raw
  artifact; artifact escaping the profile directory; bad hash; NCU metric
  names; roofline without denominator; duplicate next-experiment causes;
  invalid tool; `check-diagnosis` CLI exit codes; `profile --diagnosis` records
  the check path.
- Existing v14 suite must stay green (campaign/duel/benchmark/provenance
  tests). No operator branch is added to `campaign.py`, `duel_evidence.py`,
  `kda.py`, `paired_stats.py` or `profile_diagnosis.py`.

## Generalization plan

- Two measured families (mctlass, mcoplib) are regression, not transfer
  evidence. The unseen family is a third, disjoint library family, bound by
  package/task/evaluator hashes at freeze.
- The unseen test produces a novel candidate source, correctness (positive
  matrix + negatives + invariants), source/binary hashes, device/clock
  evidence and an in-process benchmark against the pinned-source baseline.
- The unseen result is `Observed` at most, never a promotion on a mean. If the
  package/workspace cannot be built or the candidate cannot pass correctness,
  the campaign records the blocker and stops without a generalization claim;
  a template-only A/A is not substituted.

## Keep/Revise/Reject

Keep if: the canonical contract retains every required evidence field,
command, gate and stop condition and is operator-neutral; the checklists exist
and are linked; the diagnosis checker accepts only measured observations with
tool + raw artifact, rejects NCU names and invented rooflines, and is wired
into `kda.py profile`; the v14 suite still passes; the v15 campaign is frozen
before every formal stage and uses the v14 freeze/duel/split mechanism; the
measured families are rerun under v15 with one duel pair each and 24 paired
items; the unseen family is established, hash-bound, absent from
selection/duel, and produces a novel candidate with correctness and a
benchmark; a real C500 profile/diagnosis record exists; and no operator
branch, parallel framework, Skill tree, MCTS/RL default or Wiki edit exists.

Falsifier: if the canonical contract drops a required evidence field, command,
gate or stop condition, or gains an operator/library branch; if the diagnosis
checker accepts an unmeasured/non-raw metric, an NCU metric name or an
invented roofline denominator; if a formal stage precedes the freeze or a bound
file changes after it; if the measured families are not rerun or a duel pair is
missing/mismatched; if the unseen family was previously used or enters
selection/duel; if the test result is only a template A/A; if the Wiki is
edited; then Revise or Reject v15.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no 2x2 Agent x Wiki milestone; no Wiki edit; no second workflow or Candidate
database; no operator/shape/library branch in KDA; no promotion on mean
speedup; no agent-authored evaluator across arms; no gate widening; no copying
NCU metric names or thresholds without MACA evidence.

## Implementation order

1. Write this plan (done before implementation).
2. Implement `profile_diagnosis.py`, the `profile --diagnosis` /
   `check-diagnosis` CLI and tests.
3. Reduce `prompts/task-workspace.md`, add the five checklists and the
   contract lint test; run the full suite.
4. Build the unseen test package/workspace and the v15 measured workspaces;
   run development pretests only.
5. Freeze the v15 campaign; run the measured rounds and duels; write
   selection; run the unseen test and the profile/diagnosis record.
6. Verify the freeze hash, package hashes, split, paired items, duel pairs,
   ledgers and negative controls; write `docs/evidence/rsi-v15/`, the
   metax-eval campaign evidence and the Wiki handoff; append the result and
   the Keep/Revise/Reject verdict here.

## C500 campaign result

Campaign `rsi-v15-generalization`; frozen manifest
`d8fd804b25d4977c1a6f50256c60870672bb7575ebde50beee0105236b75070d`;
split `6ef34e802bbceb36b60419763b4a017374f3dab2ad475ba7d03629d93a789c90`;
freeze record `8c7aafd866ce287b9c8740eb000cd59e56b2e0de46578578c6baae6983cc924f`;
campaign code `4efaeb9`, 221 unit tests; the post-campaign `9041ed4`
(profile-summary check path) is unit-tested but is not part of the C500
campaign; Wiki commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`. The A/A
estimator is the v14
pre-registered `arm-median-half-split` pilot (`46528f56…`) reused unchanged;
the per-workload 3.0% threshold is unchanged. The test family is the new
`mcflashinfer-block-sparse-offsets` package, absent from the measured
workloads, the selection and the duels.

### Measured families and campaign duels

| Family | run_001 | run_002 | run_003 | Correctness | Selection | Campaign duel |
|---|---|---|---|---|---|---|
| mctlass | 0.9997x | candidate_001 1.7982x | candidate_002 1.0172x | 7/7 each | candidate_001 | 6 wins / 0 regressions, weighted +37.85%, same-binary, strict gate passes |
| mcoplib | 1.0000x | candidate_001 0.9980x | candidate_002 1.1097x | 9/9 each | candidate_002 | 2 wins / 0 regressions, weighted +5.64%, two modules, campaign gate passes; strict gate rejects |

The mctlass clock pair is 1125/1125 MHz (the mcoplib pair is 1125/1125 MHz). The
mctlass arm-median A/A maxima are 0.183/0.064/0.030%; the mcoplib maxima are
2.135%. Selection uses the pilot-chosen estimator: mctlass candidate_001
paired CI 1.5669 [1.3967, 1.7579]; mcoplib candidate_002 CI 1.0470 [0.9781, 1.1208]. Paired 24 items: geometric 1.2022 [1.0989, 1.3152] (descriptive). The pooled number mixes families/candidates and is not a promotion
claim.

### Unseen held-out family

The test family is `mcflashinfer-block-sparse-offsets` (McFlashInfer
`4d23f89fab846c48f40dc096a90fcb2b3ea3e006`, `include/flashinfer/page.cuh`
`BlockSparseIndicesToVectorSparseOffsetsKernel` + `csrc/page.cu`). It has no
prior KDA workspace, package, campaign ledger or run; the round-4
`paged-kv-gather`/`causal-prefill-attention` evidence is a different operator
family, and the Wiki has no template for it. The baseline is a pinned-source
standalone port with the library's grid-of-SMs launch; the candidate is a new
`split_position_chunks` kernel that splits each batch across eight blocks.
The family is test-only and ran after `selection.json`.

The correctness matrix passed on 9 workloads (5 benchmark + 4 edge), 9 baseline-arm cases, 5 negatives and 3 invariants; both arms match the int64 reference exactly. The benchmark is the KDA ABBA protocol (8 groups, 2.0 ms
floor, shared burst, 3.0% arm-median A/A threshold, warm XCORE handshake):

| Workload | Baseline ms | Candidate ms | Speedup | A/A (arm-median) |
|---|---|---|---|---|
| main | 0.01480 | 0.00939 | 1.576x | 0.217% |
| large | 0.00817 | 0.00922 | 0.886x | 1.207% |
| mixed | 0.00956 | 0.00928 | 1.031x | 0.445% |
| block24 | 0.00820 | 0.00762 | 1.077x | 0.193% |
| batch1 | 0.04520 | 0.01475 | 3.065x | 0.593% |

The candidate is correct on every workload and both arms; the held-out result
is mixed: it wins when the batch is smaller than the SM count and regresses
the B=32 case once the baseline already fills the device. It is an
`Observed` transfer result, not a promotion on a mean and not a selection
input.

### Profiler diagnosis

The real C500 profile attempt recorded mcTracer as `failed`
(`returncode=124`, RPC endpoint timeout) and mcProfiler as `manual_required`
(not installed). The checked diagnosis cites measured mx-smi XCORE readings
(1125 MHz, boost, before and after the warm benchmark) as the only `observed`
data, keeps the occupancy hypothesis unverified and names three experiments
that would distinguish block-scheduling overhead, SM occupancy and memory
bandwidth. `diagnosis_check.json` passes; no NCU metric name, threshold or
roofline denominator was used.

### Ledgers, freeze and controls

Final formal ledger entries: mctlass 11/11 latest formal stages clean, mcoplib 10/10 latest formal stages clean,
bsparse 3/3 latest formal stages clean, all with `agent_dirty=false`, the frozen manifest hash
and exit code 0; the pre-freeze `run_dev*` entries are preserved as
non-formal. `verification.json` checks the freeze hash, package/task/evaluator
hashes, split roles, 24 paired items, both campaign duels, the strict
same-binary control (mctlass passes, the two-module mcoplib document is
rejected by `--check-duel`), test-after-selection order, exact test workload
set, workspace checks, ledger fields and the negative controls (freeze
mismatch, split mismatch, test workload in validation, test without
selection, duel pair mismatch, test-package duel pair). All controls rejected the invalid documents; the valid checks passed..

### Wiki handoff

`campaign-v15/wiki_candidates.jsonl` has three scoped mechanism/principle/
pattern candidates; `campaign-v15/query-regression.jsonl` has six queries
across mctlass, mcoplib, softmax, tileops, McFlashInfer append-paged-KV and the
unseen block-sparse family (3 hit, 2 wrong, 1 miss). The failures are recorded in
`campaign-v15/WIKI_ISSUES.md` and appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.

### Verdict and falsifier

**Keep v15.** The canonical contract keeps every evidence schema, command,
gate and stop condition and passes the consistency lint; the diagnosis checker
rejects unmeasured metrics, NCU names and invented rooflines and is wired into
`kda.py profile`; the v14 suite is still green (221 tests); the campaign is
frozen before every formal stage; both measured families were rerun with one
pre-registered duel pair and 24 paired items; the unseen family is hash-bound,
test-only and produced a novel correct candidate with a benchmark; the real
C500 profile/diagnosis record is checked; and no operator branch, parallel
framework, Skill tree, MCTS/RL default or Wiki edit exists.

Caveats: the unseen result is mixed (small-batch wins, large-batch
regression), so it is an observation, not proof that optimization transfers;
the A/A pilot is reused from v14 rather than re-run, though it was
pre-registered and the 3.0% gate is unchanged; mcTracer and mcProfiler could
not produce hardware-counter data in this container; per-stage agent tokens
are not instrumented (the campaign total is measured separately).

Falsifier: if the canonical contract drops a required evidence field, command,
gate or stop condition or gains an operator/library branch; if the diagnosis
checker accepts an unmeasured/non-raw metric, an NCU name or an invented
roofline denominator; if a formal stage precedes the freeze or a bound file
changes after it; if a measured family is not rerun or a duel pair is
missing/mismatched; if the unseen family enters selection or a duel; if the
test result is only a template A/A; or if the Wiki is edited, then Revise or
Reject v15.
