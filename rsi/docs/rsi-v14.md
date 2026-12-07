# RSI v14 — campaign-level formal duel, frozen campaign and an unseen held-out family

Status: implemented on branch `rsi/v14` from `rsi/v13` at `154cb54`. The
scope/tests/C500/generalization plan below was committed at `7594f88` before
the implementation; the v14 code is `8a111ac` (200 unit tests); the final C500
campaign result is appended after the plan. One major change: the
campaign-level formal duel. It is reversible, does not change the 3.0% A/A
threshold or the strict v12 same-binary gate, and adds no operator-specific
branch to KDA.

One major change: a **campaign-level formal duel** for every measured family,
pre-registered in a frozen campaign manifest and checked by KDA. Supporting
observation fixes are absolute ledger paths and token accounting. The evidence
adds a truly unseen held-out operator family, a pre-campaign A/A variance
pilot, and a Wiki handoff. The KDA core remains operator-neutral: no
operator/shape/library branch, no new evaluation repository, no per-operator
Skill tree, no default MCTS/RL, and no 2x2 milestone.

## Scope

### 1. Campaign-level formal duel (the major change)

The v12 duel is a same-task, same-binary, in-process artifact for one package.
v14 makes a duel a **campaign-level, per-measured-family** requirement:

- The campaign manifest declares exactly one `duel_pairs` entry for every
  measured package: incumbent run/id, candidate run/id, duel run, duel build
  run, package id and operator family. The pair is frozen with the rest of the
  manifest, so the challenger and incumbent are pre-registered.
- A duel stage for a campaign must produce a document whose pair matches the
  frozen entry. The check joins:
  - `document.run_id` == pre-registered `duel_run`;
  - `document.incumbent_id` / `candidate_id` == pre-registered ids;
  - `document.incumbent_run` / `candidate_run` / `duel_build_run` ==
    pre-registered run ids (the v14 package drivers record these fields);
  - `document.task_package` hashes == the measured package;
  - the existing operator-neutral duel policy/workload checks (same process,
    per-workload paired deltas, ABBA groups, frozen guard weights, lambda,
    broken-fraction cap, A/A threshold, clock, device, source/binary hashes).
- The v12 same-binary gate is **not weakened**: `--check-duel` keeps requiring
  `same_binary: true`. A campaign-level duel may truthfully record two modules
  in one process (`same_binary: false`) when the package's existing runner
  measures an incumbent module and a candidate module in one process; the
  campaign check requires `same_process: true`, per-arm source/binary hashes and
  the same paired-window policy. The document states which topology was used.
- Each measured family gets one pair; the test family never has a duel and is
  never a duel workload.
- The duel is a promotion/consistency artifact, not a new benchmark gate and
  not a replacement for the paired log-speedup CI. The campaign selection cites
  both the benchmark rounds and the duel; a correctness failure still
  disqualifies the candidate.

The KDA core only reads names/hashes/documents. It does not know a GEMM, MoE,
attention or library name; the package owns its driver, workload names,
tolerances and policy.

### 2. Frozen campaign before any formal run

The v13 manifest was amended during fixture setup. v14 changes the protocol:

- Fixture pretests (build/validate/benchmark on a `run_dev`) run **before** the
  campaign manifest is frozen. They are development evidence and are not
  formal campaign evidence.
- The campaign manifest is frozen once: `campaign-v14/campaign.yaml` plus a
  `campaign-freeze.json` record with the manifest sha256, the KDA code commit,
  the package/task/evaluator hashes, the Wiki commit/pin used for the handoff
  and the freeze timestamp. The hash is the frozen hash.
- No edit to the manifest or to a bound package/task/evaluator/held-out file
  after the freeze. If a formal run exposes a fixture defect, the failed
  attempt is preserved and the formal stage may be retried with the same
  manifest; if the fix changes a bound file, the campaign is abandoned and a
  new campaign id (`rsi-v14-generalization-b`, then `-c`, ...) is frozen with a
  new hash. All formal stages rerun under the new campaign. Earlier attempts
  are preserved but are not positive evidence.
- The campaign ledger entries and the verification record carry the frozen
  manifest hash. A verification step proves that the final evidence's manifest
  hash is the freeze hash.

### 3. Truly unseen held-out operator family

The held-out test family is **McFlashInfer paged batch decode**
(`mcflashinfer-batch-decode`), a new library/operator family:

- Not in the excluded set (`mctlass`, `mcoplib`, `softmax`, `FlashMLA`,
  `cumprod`, `rmsnorm`, `gemm`).
- No KDA task workspace, package, campaign ledger or run exists for it before
  v14. The search covers `metax-tasks/` (no matching workspace), the v11-v13
  metax-eval campaign/package trees (no matching package or ledger) and the KDA
  v11-v13 docs/tests (only the optional "mcflashinfer" mention in the v13 plan
  and observation notes, never a task or run).
- The Wiki template `artifacts/templates/mcflashinfer-batch-decode` is a
  pinned, provenance-recorded artifact (McFlashInfer
  `4d23f89fab846c48f40dc096a90fcb2b3ea3e006`, retrieved 2026-12-04, C500
  validation record, per-file sha256). It is the build input, not prior task
  evidence.
- The test family is used only after the measured-family selection. It is
  absent from the measured workloads, the selection decision and the duels.
  Its correctness and its template benchmark are recorded as a held-out
  observation, not as a selection input.
- If the unseen status cannot be established at freeze time, v14 records a
  **blocker** and does not substitute an old family. The fallback is no formal
  campaign, not a fake held-out family.

### 4. A/A gate estimand via a pre-campaign variance pilot

The frozen benchmark threshold stays 3.0% per workload. The estimator used for
the campaign-level gate is chosen by a variance pilot **before** the freeze:

- Pilot data: one baseline A/A round per measured family (mctlass, mcoplib) on
  the v14 package, not a formal campaign stage.
- For each workload and family, compute both the legacy window-pair A/A
  (`aa_measured_pct`) and the arm-median half-split A/A
  (`aa_arm_median_pct`) from the same raw windows.
- Pre-registered rule: choose the estimator with the smaller pooled
  p95/max A/A across families; if the two are within 0.02 percentage points,
  choose the arm-median half-split (the estimator used by the formal duel).
- Record the pilot as `campaign-v14/variance-pilot.json` with both estimators,
  per-workload values, the rule, the chosen estimator and a sha256. The
  campaign manifest binds the pilot file hash and sets
  `policy.aa_estimator` to the chosen value. The manifest loader rejects a
  mismatch.
- The campaign-level benchmark check compares the chosen estimator to the same
  frozen 3.0% threshold. The legacy benchmark gate remains available and
  unchanged; this is a campaign-level pre-registered estimand, not a widened
  gate.

### 5. Observation fixes

- **Absolute ledger paths.** Attempt-ledger entries record absolute
  `log_dir`, `attempt_dir` and declared-artifact paths, so evidence can be
  joined from another working directory. The external ledger and campaign
  ledger are already absolute; this closes the run-scoped path gap.
- **Token accounting.** `kda.py run` accepts an explicit non-negative
  `--tokens N` and records it in the attempt/experience ledger; the campaign
  summary records measured agent tokens with a `token_source`. A missing count
  is `not_instrumented` with a reason, never zero-by-default. The campaign
  budget carries the planned token budget; the evidence carries the measured
  number.

### 6. Wiki handoff (produce only, never edit the Wiki)

v14 produces, outside the Wiki:

- `wiki_candidates.jsonl`: mechanism/principle/pattern candidate records with
  `candidate_id`, `kind`, `scope` (`operator_family`, `library`, `chip`,
  `sdk`, `dtype`, `shape`), `claim`, `evidence_refs`, `confidence`,
  `applies_to`, `counterexamples`, `status` (`proposed`), `created_at`.
- `WIKI_ISSUES.md`: exact query, returned page id/snippet, expected vs actual,
  impact and evidence, one entry per issue.
- `query-regression.jsonl`: a query regression set across at least three
  operator families, including the unseen query family
  `mcflashinfer-batch-decode`; each row records the family, exact query,
  expected page ids, observed page ids, hit/miss/wrong and evidence.

Queries go through the Wiki's own `query.py`/`get_page.py`/`get_code.py`.
KDA and the campaign runner do not edit the Wiki, do not copy Wiki prose into
the KDA repository, and do not create a second knowledge base.

## Campaign manifest v14 schema (additions)

Existing v13 fields stay. New/required for v14 campaigns:

```yaml
campaign_id: rsi-v14-generalization
kda_commit: <v14 code commit>
wiki_commit: <Wiki submodule commit or null>
evaluator_packages: [...]           # measured mctlass/mcoplib + test mcflashinfer
workloads: [...]                    # by family/library/chip/sdk/dtype/shape
duel_pairs:
  - package_id: <measured package>
    operator_family: <family>
    incumbent_run: <run id>
    incumbent_id: <candidate id>
    candidate_run: <run id>
    candidate_id: <candidate id>
    duel_run: <run id>
    duel_build_run: <run id>
variance_pilot:
  path: <path>
  sha256: <sha256>
  chosen_estimator: legacy-window-pair | arm-median-half-split
budget:
  wall_min: <n>
  gpu_minutes: <n>
  tokens: <planned int or not_instrumented>
  attempts: <n>
  k_repeats: 1
  paired_items: 24
  measured_arms: [candidate_001, candidate_002]
  mde_pct: 3.0
policy:
  aa_estimator: <chosen estimator>
  ...
selection:
  decision_ledger: <absolute path>
  required_for_test: true
```

Loader rules added to v13:

- `duel_pairs` may be absent for a v13-style campaign; if present, exactly one
  pair per measured family, measured package only, disjoint from the test
  family, non-empty run/id fields, incumbent != candidate, unique duel/build
  runs, and the measured package's task.yaml has a `commands.duel` entry.
- `variance_pilot` may be absent; if present, path/hash/shape are checked and
  `policy.aa_estimator` must equal `chosen_estimator`.
- `duel_pairs` and the test family cannot overlap; a test package cannot have a
  duel pair.

## Campaign-level duel check

`campaign.check_duel_pair(contract, package_id, document)` returns problems:

- no frozen pair for the package; duplicate/missing family pair;
- package is test or not measured;
- `document.run_id`/`incumbent_id`/`candidate_id`/`incumbent_run`/
  `candidate_run`/`duel_build_run` mismatch;
- document's `task_package.package_id`/`task_yaml_sha256` mismatch;
- a test workload appears in the document;
- the document is not `same_process: true`, or a per-arm source/binary hash is
  missing.

The existing `duel_evidence.check_duel` checks the policy/workload arithmetic.
`--check-campaign-duel` calls it with `require_same_binary=False` only for the
campaign case; `--check-duel` keeps `require_same_binary=True`. The strict v12
gate and its negative controls are unchanged.

## Split and C500 evidence plan

Campaign `rsi-v14-generalization`, frozen after fixture pretests.

| Role | Family/library | Package/workspace | Device | Runs |
|---|---|---|---|---|
| measured | mctlass dense GEMM | `mctlass-dense-gemm-v14` / `metax-tasks/v14/mctlass-dense-gemm` | GPU 2 | run_001 baseline, run_002 candidate_001, run_003 candidate_002, run_004 duel build/duel |
| measured | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` / `metax-tasks/v14/mcoplib-moe-gate` | GPU 1 | run_001 baseline, run_002 candidate_001, run_003 candidate_002, run_004 duel |
| test | McFlashInfer paged batch decode | `mcflashinfer-batch-decode-v14` / `metax-tasks/v14/mcflashinfer-batch-decode` | GPU 1 (sequential after mcoplib) | run_001 template, after selection |

- Measured rounds: 3 per family (baseline + two candidates), build/validate/
  benchmark; 7 mctlass benchmark workloads (including the package held-out
  shape) and 5 mcoplib benchmark workloads (plus 4 correctness-only edge
  cases), all under the frozen package contract.
- Paired items: (7 + 5) measured workloads x 2 candidates x 1 repeat = 24,
  satisfying the v13 20+ paired-item route; `k_repeats=1`, MDE 3.0%,
  pre-registered.
- Pre-registered duel pairs:
  - mctlass: incumbent run_001 (`candidate_000`) vs candidate run_002
    (`candidate_001`), duel run_004; same-binary all-arm build.
  - mcoplib: incumbent run_001 (`candidate_000`) vs candidate run_003
    (`candidate_002`), duel run_004; two modules (incumbent run_001 and
    candidate run_003) measured in one process, `same_binary: false`.
- The campaign-level duels run after the measured rounds and before the test;
  the selection decision is recorded before the test. The test is never used by
  selection or by a duel.
- Test family: the pinned McFlashInfer template; build, correctness matrix
  (positive and declared negatives), and the template's event-timed benchmark
  (A/A, median, no candidate speedup claim). It is a held-out observation.
- Negative controls (check-only unless noted):
  - no frozen pair for a measured family (exit 5);
  - a pair naming the test package (exit 5);
  - a pair naming a non-measured package (exit 5);
  - a duplicate pair/family (exit 5);
  - a duel document with the wrong incumbent/candidate/duel/build run or wrong
    arm id (exit 5);
  - `same_binary: false` through the strict `--check-duel` (exit 5) while the
    campaign check accepts the truthful two-module document (exit 0);
  - a manifest/task/evaluator/held-out hash mismatch (exit 5/2);
  - a test workload in validation or selection (exit 5);
  - a test stage before selection (exit 5);
  - an A/A estimator/pilot mismatch (exit 5);
  - a manifest edited after the freeze (freeze hash mismatch; exit 5);
  - a measured family without a duel or with a test workload (exit 5);
  - valid measured validation, valid test after selection, valid campaign
    duel pair (exit 0).
- Ledgers: absolute external attempt ledgers plus campaign
  `experience.jsonl`/`issues.jsonl`/`decisions.jsonl`; every final entry carries
  the frozen manifest hash, KDA commit, package hashes and `agent_dirty=false`.
  Failed/dirty attempts are preserved but excluded from positive evidence.
- Token accounting: planned budget in the frozen manifest; measured agent
  tokens and `token_source` in the campaign experience/summary; unavailable
  counts are explicit `not_instrumented` with a reason.

### Pre-campaign pretest and freeze order

1. Implement the KDA change and tests; commit the v14 code.
2. Build the v14 packages/workspaces and the unseen template fixture; run
   `run_dev` pretests only.
3. Run the A/A variance pilot; write and hash `variance-pilot.json`.
4. Write `campaign.yaml`; run the loader; write `campaign-freeze.json` with the
   manifest sha256; assert the hash before every formal family.
5. Run the formal measured rounds and duels; write selection; run the test.
6. Verify: freeze hash, package/task/evaluator hashes, split, 24 paired items,
   duel pair checks, estimator check, ledgers, negative controls.
7. Write `docs/evidence/rsi-v14/`, the metax-eval campaign evidence, the Wiki
   handoff records and the Keep/Revise/Reject result.

## Tests

Unit/integration (added to the v13 suite; no operator branch in KDA core):

- Campaign loader: `duel_pairs` absent (v13 compatibility); one pair per
  measured family; duplicate/missing/test/non-measured pair; missing run/id
  fields; incumbent == candidate; missing package `commands.duel`; variance
  pilot hash/shape/estimator mismatch; `policy.aa_estimator` mismatch.
- `check_duel_pair`: exact match passes; each field/run/id/package mismatch
  fails; a test workload in the duel fails; a two-module document with
  `same_binary: false` passes only the campaign check.
- `duel_evidence.check_duel`: strict default still rejects `same_binary:
  false`; campaign mode requires per-arm hashes and `same_process: true`.
- A/A estimator: legacy and arm-median selection; missing field; threshold
  remains 3.0%; pilot-chosen estimator mismatch.
- Ledger paths: `attempt_dir`, `log_dir` and declared paths are absolute;
  `--tokens` records a non-negative integer, rejects negative/missing campaign;
  `tokens=not_instrumented` is explicit.
- CLI: `--check-campaign-duel`, `check-benchmark --campaign`, campaign duel
  ledger fields; no-campaign path unchanged.
- Regression: v13 split/selection/negative-control tests; no operator names in
  `campaign.py`, `duel_evidence.py`, `kda.py`, `paired_stats.py`.

## Generalization evidence

- Two measured operator families/libraries (mctlass, mcoplib) and one truly
  unseen held-out family (McFlashInfer batch decode), hash-bound at freeze.
- The split is by family/library/chip/SDK/dtype/shape, not random rows. The
  test family is absent from the measured workload list, the selection decision
  and the duel pairs.
- Each measured family has one campaign-level formal duel (candidate vs
  incumbent), pre-registered before any formal run; the strict v12 same-binary
  check is unchanged.
- The A/A estimator is chosen by a pilot before the freeze and checked against
  the same 3.0% threshold.
- The same-task v11/v12/v13 runs remain regression checks, not generalization
  evidence. A one-family held-out success is `Observed`, not `Verified`.
- The Wiki handoff is produced as candidates/issues with scope; no Wiki edit,
  no per-operator Skill tree, no new evaluation repository.

## Keep/Revise/Reject

Keep if: the campaign manifest is frozen before any formal run and the final
evidence carries the frozen hash; no bound file changed after the freeze except
through a new campaign id; the unseen family is established and never used in
selection; every measured family has one pre-registered campaign-level duel
whose pair/ids/runs/hashes match; the strict same-binary duel still rejects a
false `same_binary`; the variance-pilot estimator is pre-registered and the
3.0% gate is not widened; the measured campaign has two families and 24 paired
items; absolute ledger paths and token accounting are recorded; the Wiki
handoff has candidates with scope and a query regression set including the
unseen query family; and no operator/shape/library branch, parallel framework,
Skill tree, MCTS/RL default or Wiki edit exists.

Falsifier: if a formal run precedes the freeze or an amended manifest is used
as positive evidence; if the unseen family was previously used or enters
selection/duel; if a measured family lacks a campaign-level duel or a pair
mismatch is accepted; if `same_binary: false` passes the strict `--check-duel`;
if the A/A estimator is chosen after seeing formal results or the threshold is
widened; if fewer than two measured families or 20 paired items remain; if the
ledger paths are non-absolute or token counts are fabricated; if a Wiki edit or
operator-specific branch exists, then Revise or Reject v14.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no 2x2 Agent x Wiki milestone; no Wiki edit; no second workflow or Candidate
database; no operator/shape/library branch in KDA; no promotion on mean main
speedup; no agent-authored evaluator across arms; no gate widening.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the generic campaign-duel pair schema/check, variance-pilot
   binding, estimator check, absolute paths and token flag; add tests.
3. Commit the v14 code; build the v14 packages/workspaces and the unseen
   fixture; run development pretests.
4. Run the variance pilot; freeze the campaign; record the hash.
5. Run the formal measured rounds, campaign duels, selection and unseen test.
6. Verify, write the Wiki handoff records and the evidence index; report
   Keep/Revise/Reject with the falsifier.

## C500 campaign result

Campaign `rsi-v14-generalization`; frozen manifest
`62d9c9d2249c69fd7877a5d7d39e1c413ad05caa960bf7e3c42b0325e496b5d7`;
split `c7618bb138216faa30ecfa6df99c8c8cb55a5ad730b7e84d0aa7542cc370e1ea`;
freeze record `ca974f17eddf40577993eeaa048c9992ee1f3ed921aab576cd30e0779dc9ee00`
(frozen before every formal campaign stage); KDA code `8a111ac`, 200 unit
tests; Wiki commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`. The variance
pilot (`46528f56…`) chose `arm-median-half-split` (max 0.150% versus 0.405%
for the legacy window-pair over the same 12 development workload items); the
3.0% threshold is unchanged.

### Measured families and campaign-level duels

| Family | run_001 | run_002 | run_003 | Correctness | Selection | Campaign duel |
|---|---|---|---|---|---|---|
| mctlass | 1.0016x | candidate_001 1.7871x | candidate_002 1.0122x | 7/7 each | candidate_001 | 6 wins / 0 regressions, weighted +37.90%, same-binary, strict gate passes |
| mcoplib | 0.9999x | candidate_001 0.9979x | candidate_002 1.1096x | 9/9 each | candidate_002 | 2 wins / 0 regressions, weighted +5.64%, two modules (`same_binary: false`), campaign gate passes; strict v12 gate still rejects it |

The mctlass clock pair is 1125/1125 MHz; the mcoplib 1125/1125 MHz. The
mctlass arm-median A/A maxima are 0.171/0.183/0.101% and the mcoplib
0.038/0.024/0.027%. The mcoplib duel samples its after clock while a warm hold
keeps the runner busy (1125 MHz boost); the first dev attempt sampled 428 MHz
idle and was rejected, then fixed and preserved.

Selection uses the pilot-chosen estimator: mctlass candidate_001 paired CI
1.5671 [1.3976, 1.7571] (MDE-positive) with weighted 1.6201; mcoplib
candidate_002 CI 1.0469 [0.9764, 1.1225] (descriptive, CI includes 1) with
weighted 1.0571. The selected candidates match the pre-registered duel pairs.

Paired 24 items: pooled 1.2023 [1.0987, 1.3156] (descriptive); mctlass 1.3513
[1.1976, 1.5247]; mcoplib 1.0209 [0.9877, 1.0552]. The pooled number mixes
families/candidates and is not a promotion claim.

### Unseen held-out family

The test family is the pinned McFlashInfer paged batch-decode template. It has
no prior KDA workspace, package, ledger or run; only the v13 plan and
observation notes mention it as an optional future family. Its source is a
pinned Wiki template (McFlashInfer `4d23f89…`, retrieved 2026-12-04), so this
is a template build/correctness/A/A observation, not optimization-transfer
evidence. The formal test ran on GPU 1 after `selection.json`; correctness
passed on the one work item (`batch_decode`), the template median is
0.013624 ms, A/A 0.0587%, and the raw `cuda_visible_devices`/clock PCI bus are
bound to the GPU 1 probe. It is not a selection or duel input.

### Ledgers, freeze and controls

Final campaign-hash entries: mctlass 11/11, mcoplib 10/10, mcflashinfer 3/3,
all with `agent_commit=8a111ac`, `agent_dirty=false`; history equals final for
the measured families, and the test history is 3. The campaign `issues.jsonl`
has 4 entries (the fixed mcoplib after-clock sample, the mcflashinfer dev
device default, the duel-run collision, and the test template protocol
limitation); `decisions.jsonl` has the selection and test decisions;
`experience.jsonl` has 28 records. A runner-wrapper failure (a relative
selection path) is preserved in `campaign-v14/stage-log.jsonl`; it did not
enter the KDA attempt ledger, and the successful test build followed.

Negative controls: manifest edited after freeze (5), split hash mismatch (5),
package hash mismatch (5), one measured family (5), missing duel pair (5),
duplicate duel pair (5), test workload in validation (5), test without
selection (5), duel pair mismatch (5), duel document `valid=false` (5), test
workload in a duel (5), strict `--check-duel` on the two-module mcoplib duel
(5); valid test with selection (0), measured validation (0), campaign
two-module duel (0), mctlass campaign duel (0), freeze check (0). Workspace
checks for all three workspaces and campaign `check-benchmark` for mctlass and
mcoplib return 0.

Token accounting: the campaign-level transcript measurement after the v14
user message reports 59,125,289 tokens (227 assistant messages; 58,910,190
input, 215,099 output; source `claude-code session transcript`). Per-stage
counts remain `not_instrumented`; the experience ledger carries a
`token_accounting` record with the measured campaign total and source.

### Wiki handoff

`campaign-v14/wiki_candidates.jsonl` has five mechanism/principle/pattern
candidates with `scope`; `campaign-v14/query-regression.jsonl` has six queries
across mctlass, mcoplib, softmax, mcflashinfer (the unseen query family) and
tileops (4 pass, 2 fail). The two failures are recorded in
`campaign-v14/WIKI_ISSUES.md` and appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`: the mctlass family query puts the operator
template at rank 6, and the softmax family has no Wiki page. No Wiki file was
edited.

### Verdict and falsifier

**Keep v14** (campaign-level, with the boundaries below). The manifest is
frozen, no bound file changed after the freeze, the unseen family is
hash-bound and test-only, every measured family has one pre-registered
campaign-level duel, the strict v12 same-binary gate still rejects the
two-module document, the variance-pilot estimator is pre-registered against
the unchanged 3.0% threshold, 24 paired items cover two families, the ledger
paths are absolute, token accounting is measured, and the Wiki handoff has
scoped candidates plus a cross-family query regression. The KDA core has no
operator branch.

Caveats: the held-out family is a template observation, not evidence that
optimization transfers to a new library; the mcoplib selection CI includes 1
and is descriptive; the mcoplib campaign duel is two-module while the v12
strict same-binary gate remains a separate stronger artifact; the test family
uses its own A/A protocol and no KDA benchmark gate; per-stage tokens are not
instrumented. The v14 Keep is a campaign-mechanism Keep, not a generalization
or performance proof.

Falsifier: if a formal run precedes the freeze or an amended manifest is used
as positive evidence; if the held-out family enters selection or a duel; if a
measured family lacks a campaign-level duel or a pair mismatch is accepted; if
`same_binary: false` passes the strict `--check-duel`; if the estimator is
chosen after formal results or the 3.0% threshold is widened; if fewer than
two measured families or 20 paired items remain; if ledger paths are not
absolute or token counts are fabricated; if the Wiki is edited or the KDA has
an operator-specific branch, then Revise or Reject v14.
