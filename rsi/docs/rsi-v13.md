# RSI v13 — campaign manifest, split enforcement, and the experience ledger

Status: implemented on branch `rsi/v13` from `rsi/v12` at `f153714`; code
`d7d6ee2`; 189 unit tests. The scope/tests/C500/generalization plan below was
written before implementation, as required. One major change: a campaign
measurement layer. It is reversible, does not widen a benchmark gate, and does
not add an operator-specific branch to KDA. C500 evidence is in
`docs/evidence/rsi-v13/`; verdict **Keep** (with the caveats in the result
section).

## Scope

The change makes a campaign's measurement observable and generalizable:

1. **Campaign manifest** — a frozen `campaign.yaml`/JSON with KDA/Wiki commit
   ids, evaluator package hashes, workload/split hashes, budget, MDE and
   K/paired-item count. A manifest hash/split hash/package hash mismatch fails
   the campaign before a stage runs.
2. **Probe/validation/test split** — workloads carry `operator_family`,
   `library`, `chip`, `sdk`, `dtype`, `shape` and a `role` (`probe`,
   `validation`, `test`). The split is by family/regime, never random shape
   rows. A probe/validation stage that includes a test workload fails; a test
   stage that includes a probe/validation workload fails; a test stage
   requires a completed selection decision. At least two measured operator
   families/libraries and one unseen held-out family are required by the
   manifest.
3. **Append-only issue/decision/experience ledger** — `issues.jsonl`,
   `decisions.jsonl`, `experience.jsonl` outside the task workspace, with
   required fields and null/reason semantics. The attempt ledger records the
   campaign id, manifest hash, split role and selection hash (the latter for
   the test role).
4. **Paired statistics** — a generic paired log-speedup helper that adjusts
   each workload by its measured A/A noise first, then reports the geometric
   effect, standard error and 95% CI. No mean-speedup promotion.

KDA core stays operator-neutral. Operator names, shapes, tolerances and
policies live in package `task.yaml` / campaign files. The mctlass and mcoplib
fixtures are measured families; softmax is the unseen held-out family. The
same-task v11-v12 result is only a regression check and is not cited as
generalization evidence.

## Manifest schema

Required top-level fields:

```yaml
campaign_id: <id>
kda_commit: <sha>
wiki_commit: <sha or null>
evaluator_packages:
  - package_id: <id>
    path: <path>
    manifest_sha256: <sha256>
    task_yaml_sha256: <sha256>
    evaluator_hashes: {<path>: <sha256>}
    held_out_sha256: <sha256 or null>
    operator_family: <family>
    role: measured|test
    validation_extras: [<correctness-only workload>]  # optional
workloads:
  - name: <campaign-unique name>
    package_id: <id>
    workload: <package workload name>
    operator_family: <family>
    library: <library>
    chip: <chip>
    sdk: <sdk>
    dtype: <dtype>
    shape: <canonical shape string>
    role: probe|validation|test
budget:
  wall_min: <n>
  gpu_minutes: <n>
  tokens: <n or not_instrumented>
  attempts: <n>
  k_repeats: <n>
  paired_items: <n>
  mde_pct: <n>
policy:
  promotion: <pointer>
  aa_estimator: <id>
  tie_pct: <n>
  lambda: <n>
  broken_fraction_max: <n>
  guard_weights: {<workload>: <n>}
split_sha256: <sha256 over the canonical workload list>
selection:
  decision_ledger: <path>
  required_for_test: true
notes:
  not_strict_ab: [...]
```

The loader verifies package paths/manifest hashes/task/evaluator/held-out
hashes against the package files, computes the canonical split hash, and
refuses a test family that is also measured, a test workload in probe/
validation, fewer than two measured families, fewer than 20 paired items and
K<3 (unless paired_items>=20), a missing MDE, or an unchanged manifest after
freeze. The campaign manifest is outside the task workspace.

## Split semantics

- A `probe` stage may use only probe workloads (plus package-internal
  validation-only shapes explicitly marked `probe` in the manifest).
- A `validation` stage may use probe+validation workloads, never test.
  Correctness-only cases that are not benchmark workloads can be declared in
  the package entry's `validation_extras`; they are package-scoped and never
  satisfy a test role. The mcoplib correctness matrix's edge-token cases use
  this field.
- A `test` stage may use only test workloads, and only after a selection
  decision record exists for this campaign. The benchmark/selection workload
  set is exact; a correctness matrix may also include same-family edge shapes
  declared by the test package, but every test workload must be present. The
  correctness extras are not selection evidence.
- `check-stage` validates the declared benchmark/correctness JSON workload
  names against the role; a mismatch is exit 5. The package id disambiguates
  packages that share a workload name (`main`). For the test role the harness
  is strict on benchmark stages and allows same-family correctness extras on
  validate stages; `campaign-check --allow-extras` is the check-only form.
- The unseen family is softmax. mctlass and mcoplib are measured; their
  package held-out shapes are validation, not the unseen-family test.

## Ledger schemas

`issues.jsonl` required: `issue_id`, `title`, `root_cause`, `first_seen`,
`frequency`, `impact` (low/medium/high), `evidence_refs`, `linked_task`,
`status` (open/triaged/fixed/rejected), `owner`, `updated_at`.

`decisions.jsonl` required: `decision_id`, `campaign_id`, `phase`
(selection/test), `selected` (list of candidate/family decisions),
`policy`, `duel` or `benchmark` evidence path/hash, `reason`, `falsifier`,
`evidence_refs`, `commit`, `created_at`.

`experience.jsonl` required: `campaign_id`, `run_id`, `stage`, `wiki_query`,
`pages_hit`, `used`, `miss`, `wrong`, `target_kernel_executed` (candidate id
and launch count), `wall_s`, `tokens` (or `not_instrumented`), `manual_patch`,
`retries`, `evidence_gaps`. Missing values are `null` with a `reason`.

The append-only writer rejects an existing path unless it is empty or is the
same ledger being extended; it never rewrites a record.

## Paired statistics

For each paired workload item:

```
log_speedup = log(baseline_median_ms / candidate_median_ms)
aa_log = log(1 + aa_measured_pct / 100)
adjusted = sign(log_speedup) * max(abs(log_speedup) - aa_log, 0)
```

Then `mean(adjusted)`, sample standard error, and a 95% CI (t critical for
n<30, normal otherwise). Report geometric speedup and CI; report the number of
items, the AA-adjusted log mean and the per-family breakdown. A positive CI
lower bound is required for a speedup claim; otherwise the result is
descriptive. No mean-main-only promotion.

## KDA changes

- `scripts/campaign.py`: manifest load/hash/validation, split hash, role
  check, selection gate, append-only issue/decision/experience writers.
- `scripts/paired_stats.py`: the paired log-speedup CI helper.
- `kda.py`: `--campaign`, `--campaign-role`, `--campaign-ledger`,
  `--selection`, `--experience` on `run`; `campaign-check` and
  `campaign-log` check-only/append commands; `paired-stats` command reading
  benchmark JSONs. The attempt ledger records campaign id, manifest hash,
  split role and selection hash.
- `provenance.py`: add the new modules to tool/evaluator files.
- Tests: campaign manifest valid/mismatch, split leakage, selection gate,
  issue/decision/experience schema, paired CI, CLI, backward compatibility.
- No operator names in these modules; no new repository, skills tree, MCTS/RL
  default, 2×2 milestone or Wiki edit.

## Tests

Unit/integration:

- valid manifest loads; manifest hash mismatch, split hash mismatch, package
  hash mismatch, unknown package, test family also measured, test workload in
  validation/probe, fewer than two measured families, fewer than 20 paired
  items, missing MDE, missing budget fail.
- role check: probe/validation/test workload sets; test without selection
  fails; selection record for another campaign fails.
- issue/decision/experience append-only; required fields; null/reason;
  duplicate append does not rewrite; decision/duel hash join.
- paired CI: known synthetic values, A/A adjustment, n=1 error, positive/
  negative/zero effect, t vs normal branch, MDE comparison.
- CLI: `campaign-check`, `campaign-log`, `paired-stats`; `run --campaign`
  records campaign fields; no-campaign path is unchanged.
- No operator-specific branch: grep-style test over `campaign.py`,
  `paired_stats.py`, `kda.py` for operator/family names.

## C500 evidence plan

- **Measured family 1:** mctlass dense GEMM v13 package/workspace (same
  source/candidates as v12), three formal rounds (baseline, candidate_001,
  candidate_002), six validation workloads each candidate pair.
- **Measured family 2:** mcoplib fused-MoE gate v13 package/workspace (same
  source/candidates as the v10 pilot), three formal rounds, five workloads
  each candidate pair.
- **Unseen held-out family:** softmax masked fp32 v13 package/workspace,
  test role only; run after the measured selection decision; no selection or
  edit uses it. Its package/task/evaluator hashes are in the campaign
  manifest.
- Paired items: mctlass 6 workloads x 2 candidates = 12; mcoplib 5 x 2 = 10;
  total 22 >= 20. `k_repeats=1` is acceptable because the paired-item count
  is the alternative; the manifest records the choice. MDE pre-registered
  (for example 3.0%).
- The campaign manifest binds KDA commit `rsi/v13`, Wiki commit (or null),
  each package's manifest/task/evaluator/held-out hashes, the workload split
  hash, budget and MDE. The manifest is frozen before the first formal run.
- Formal runs go through `kda.py run --campaign ... --campaign-role ...`
  with `--campaign-ledger`; the attempt ledger records campaign identity and
  experience fields. The test stage requires the selection decision record;
  a test stage before selection fails.
- Negative controls: manifest hash mutation, test workload in a validation
  benchmark, test without selection, selected family in the measured set,
  paired_items <20, missing MDE, and a test workload in the wrong package.
  Each fails with exit 5; the failed attempt is preserved.
- Paired-stats command on the measured benchmark JSONs produces the 22-item
  AA-adjusted CI; report per-family and pooled descriptive results.
- The same-task v11/v12 evidence remains the regression check only.

## Generalization evidence

- Two measured operator families/libraries (mctlass, mcoplib) and one unseen
  held-out family (softmax) are declared and hash-bound.
- The campaign split is by family/library/chip/SDK/dtype/shape regime, not
  random rows; the test family is absent from probe/validation workloads and
  from the selection decision.
- KDA core modules contain no operator/shape/library branch; the package and
  campaign files carry those facts.
- The test family result is reported as a held-out transfer observation, not
  as proof that every operator transfers. A one-family test success is
  `Observed`, not `Verified`.

## Keep/Revise/Reject

Keep if: the manifest mismatch and split leakage controls fail; the test stage
cannot run before selection; the measured campaign covers two families and 22
paired items; the paired CI is reproducible from the ledger; the unseen family
is evaluated only after selection; the attempt ledger carries campaign
identity; and no operator-specific branch, gate widening, parallel framework
or Wiki edit is present.

Falsifier: if a test workload can be used in validation/selection, if the
manifest does not bind evaluator/split hashes, if the measured campaign is
single-family or below 20 paired items, if the paired CI is not reproducible,
or if the test family is not actually unseen, Revise or Reject v13.

## Non-goals

No new eval repository; no per-operator Skill tree; no MCTS/RL default; no
2×2 Agent×Wiki milestone; no Wiki edit; no second workflow or Candidate
database. Wiki write-back remains a v14 handoff.


## C500 campaign result

Campaign `rsi-v13-generalization`, final manifest
`4c8de379834608bc544272677efcb20be93a2ca8eb5850bad603343435fe49c3`,
split `5040c8990c0110118426cfffdbda293d2ae3d4d1282067b75f30d7dc2946f478`;
KDA code `d7d6ee2`; 189 tests. The final measured runs used GPU 2 (mctlass)
and GPU 1 (mcoplib/softmax).

| Family | run_001 | run_002 | run_003 | Correctness | Selection |
|---|---|---|---|---|---|
| mctlass | 1.0014x | candidate_001 1.5995x | candidate_002 1.1405x | 7/7 each | candidate_001 |
| mcoplib | 1.0000x | candidate_001 0.9980x | candidate_002 1.1097x | 9/9 each | candidate_002 |
| softmax (unseen test) | — | candidate_001 3.0991x | — | 13/13 | not used for selection |

All benchmark checks pass; clocks 1125/1125 MHz; legacy A/A max 0.302%
(mctlass), 0.082% (mcoplib), 0.225% (softmax), under the frozen 3.0% gate.
The mctlass candidate_001 v13 binary (`608cfbc6…`) differs from v12
(`1ef228b5…`) despite the same source hash (`1aa36c46…`); candidate_002 is
the same binary. The v13 campaign is a fixture, not a v12 performance
comparison; the v12 same-task evidence remains the regression check.

Selection: mctlass candidate_001 has weighted A/A-adjusted effect 1.3886
(unweighted paired CI 1.3206 [1.1108, 1.5701], MDE-positive) versus
candidate_002 1.3623 (CI 1.3913 [1.2322, 1.5709]); the pre-registered
main=1.0/guards=0.5 weights choose candidate_001. mcoplib candidate_002 has
weighted main effect 1.1095 (unweighted CI 1.0459 [0.9741, 1.1230],
descriptive; CI includes 1) versus candidate_001 0.9981; the selection is a
descriptive fixture choice, not an MDE-positive claim. The softmax test was
run only after `selection.json`; it is not a selection input.

Paired 24 items: pooled A/A-adjusted geometric 1.2042 [1.1122, 1.3037]
(descriptive); mctlass 1.3555 [1.2376, 1.4846]; mcoplib 1.0203 [0.9868,
1.0548]. The pooled number mixes families/candidates and is not a promotion
claim; the per-family/per-candidate values are the evidence.

Ledgers: final campaign-hash entries are 9/9 mctlass, 9/9 mcoplib and 3/3
softmax, all `agent_commit=d7d6ee2`, `agent_dirty=false`. History is
preserved: mctlass 27 entries (0 failed/dirty), mcoplib 23 entries (0 nonzero
stage exits, one campaign-check failure, 8 dirty fixture attempts), softmax 3
entries. The two issues and the selection decision are in
`issues.jsonl`/`decisions.jsonl`; `experience.jsonl` has the automatic stage
records plus `target_kernel_executed` summaries for all three families.
Negative controls: test workload in validation (5), test without selection
(5), split hash mismatch (5), package hash mismatch (5), one measured family
(5); valid test with selection, measured validation, all three workspace
checks and all three package benchmark checks return 0.

The campaign manifest was amended during fixture setup (mcoplib allowlist,
validation extras, final KDA commit) before the final measured rerun; the
final positive evidence uses `4c8de3…`. Earlier attempts are preserved in the
ledgers but are not positive evidence. The mcoplib build cache allowlist and
the test-correctness-extra gap are recorded as fixed issues. The softmax test
is a prior fixture, unseen by the v13 selection but not globally new; its
result is one held-out-family observation, not general proof.

### Verdict and falsifier

**Keep v13.** The campaign manifest binds the KDA/Wiki/evaluator/workload/
split identities; the split and selection controls work; the test stage
cannot run before selection; the measured campaign covers two operator
families/libraries and 24 paired items with an A/A-adjusted CI; the unseen
softmax family is evaluated only after selection; the issue/decision/
experience ledgers are append-only; and the KDA modules contain no
operator-specific branch. The caveats above are why the result is Keep with a
descriptive/fixture boundary, not a performance promotion.

Falsifier: if a test workload can enter validation/selection, if a manifest/
split/package hash mismatch is accepted, if the measured campaign lacks two
families or 20 paired items, if the paired CI is not reproducible from the
ledger, if the test family is not actually unseen, or if the campaign requires
an operator-specific branch, Revise or Reject v13.

## Residual and v14

- Full K>=3 repeated campaigns and a variance pilot for the A/A gate estimator
  remain; v13 used the 24 paired-item route and recorded both legacy and
  arm-median statistics.
- The external ledger `attempt_dir` is workspace-relative; record an absolute
  path or an explicit workspace root.
- Tokens are not instrumented; `tokens=not_instrumented` is explicit.
- The mcoplib cross-candidate choice is descriptive; the v12 formal duel
  remains the same-task cross-binary artifact. A campaign-level formal duel
  for each measured family is v14 work.
- Wiki handoff: v13 made no Wiki query and no Wiki edit; v14 uses
  mechanism/principle/pattern candidates with scope, query regression across
  operator families, and a held-out query family.
