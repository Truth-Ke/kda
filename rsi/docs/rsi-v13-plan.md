# RSI v13 plan — campaign manifest, split, and the issue/decision/experience ledger

Status: plan only, written after the v12 Keep. Nothing here is implemented on
`rsi/v12`; the next branch starts from the v12 tip. One major change,
reversible, no benchmark-gate widening, no parallel framework, no Wiki edits.

## Inputs

- v12 residual: one formal duel makes one pair's promotion trustworthy, but a
  campaign still needs a frozen manifest, a split that prevents test leakage,
  repeated/paired measurement and a persistent issue/decision history.
- `RSI_PLAN_V2_ABSORPTION.md` §0.1: generalization over cases; mechanisms are
  operator-neutral; mctlass/softmax/FlashMLA are fixtures, not design objects.
- `WIKI_RSI_HANDOFF.md` §1.1: mechanism/principle/pattern units, scope,
  `Transferred` only after new-scope measurement, query regression set across
  operator families, held-out query family unseen.
- v11/v12 evidence: evaluator isolation and formal incumbent-duel are done;
  v13 is the measurement layer, not another evaluator rewrite.

## Goal and boundary

Make a campaign's measurement trustworthy and its conclusions transferable.
The campaign lives in the existing `metax-eval/round-cont-opt/` evidence tree
(or a sibling campaign directory); there is no new eval repository, no
`skills/` tree and no second workflow. Operator-specific shapes, tolerances
and promotion policies stay in package `task.yaml`; KDA reads them generically
and contains no `if <operator>` branch.

The same-task mctlass v11-v12 run is a regression check only. It is not
evidence of cross-operator generalization and must not be cited as such.

## Campaign manifest

A frozen `campaign.yaml` (or JSON equivalent) is hashed before the first
formal stage. A mismatch blocks the campaign with exit 5; it is never silently
continued.

```yaml
campaign_id: <id>
created_at: <date>
status: planned|running|closed
owner: <agent/harness>
kda_commit: <sha>
wiki_commit: <sha or null>
evaluator_package:
  package_id: <id>
  manifest_sha256: <sha256>
  task_yaml_sha256: <sha256>
  evaluator_hashes: {<path>: <sha256>}
  held_out_sha256: <sha256 or null>
operator_families:
  measured: [<family>, <family>]        # at least two
  unseen_held_out: <family>             # not used for editing/selection
split:
  probe: [<workload ref>]
  validation: [<workload ref>]
  test_held_out: [<workload ref>]
  split_sha256: <sha256 over canonical JSON>
budget:
  wall_min: <n>
  gpu_minutes: <n>
  tokens: <n or not_instrumented>
  attempts: <n>
  k_repeats: <n>                        # >= 3, or paired_items >= 20
  paired_items: <n>
  mde_pct: <n>                          # pre-registered
policy:
  promotion: <task package pointer>
  aa_estimator: <id>                    # locked for the campaign
  tie_pct: <n>
  lambda: <n>
  broken_fraction_max: <n>
  guard_weights: {<workload>: <n>}
evidence:
  package: <path>
  ledger: <path>
  run_ids: [...]
  duel_paths: [...]
  decision_ids: [...]
notes:
  not_strict_ab: [...]
```

Each workload reference carries `operator_family`, `library`, `chip`, `sdk`,
`dtype`, `shape`, `source` and `evidence_refs`. The manifest binds the
evaluator, held-out file, split and policy; a package/evaluator/split hash
change invalidates the campaign rather than widening a gate.

## Split rules

- Split by operator family / library / chip / SDK / dtype / shape regime, not
  by random shape rows. A validation shape may come from the same family and
  regime; the test family must be unseen by the agent, the Wiki query set and
  evaluator tuning.
- Probe may iterate and be reused; validation may select candidates but the
  reuse is recorded; test runs once after selection and rotates by campaign.
  A test workload used in an editing or selection stage fails the campaign.
- At least two measured operator families/libraries (for example mctlass and
  mcoplib; mcflashinfer optional) and one unseen family held out. The exact
  package/workload choices stay in the campaign and package, not in KDA code.
- K>=3 repeats or >=20 paired workload-items; pre-registered MDE; report all
  attempted arms including failures; compute-matched baseline; paired
  log-speedup CI after subtracting A/A noise; O/T/G where measurable. One
  observation per cell is descriptive only.

## Issue / decision / experience ledger

Append-only JSONL records outside the workspace; current Markdown files stay
as views.

`issues.jsonl`:

```json
{"issue_id": "...", "title": "...", "root_cause": "...",
 "first_seen": "...", "frequency": 0, "impact": "low|medium|high",
 "evidence_refs": ["..."], "linked_task": "...", "status": "open|triaged|fixed|rejected",
 "owner": "...", "updated_at": "..."}
```

`decisions.jsonl`:

```json
{"decision_id": "...", "campaign_id": "...", "run_id": "...",
 "candidate_id": "...", "incumbent_id": "...", "policy": {...},
 "duel": {"path": "...", "sha256": "..."}, "summary": {...},
 "decision": "candidate|incumbent|keep|revise|reject", "reason": "...",
 "falsifier": "...", "evidence_refs": ["..."], "commit": "...",
 "created_at": "..."}
```

Experience fields extend each attempt record: `wiki_query`, `pages_hit`,
`used`, `miss`, `wrong`, `target_kernel_executed` (candidate id and launch
count; a fallback is not an implementation), `wall_s`, `tokens` (or
`not_instrumented`), `manual_patch`, `retries`, `evidence_gaps`. A missing
field is `null` with a reason, never a fabricated value.

## KDA changes (one major change)

- Campaign manifest loader/checker: hash the frozen manifest, verify package/
  evaluator/split hashes, require `mde_pct`/`k_repeats` before a formal
  run, and record `campaign_id`, `split` and `mde_pct` in the external ledger.
- Generic split selector: the package declares probe/validation/test entries;
  the harness refuses a test workload in an editing/selection stage and a
  probe workload in the final test stage. No operator names in KDA.
- Append-only `issues.jsonl`/`decisions.jsonl` writers and a check-only
  command; keep the existing docs as views.
- Experience fields in the attempt ledger; the package/task supplies values,
  the harness records them.
- Paired analysis helper: reuse the v12 per-workload paired delta, wins/
  regressions, λ, broken-fraction cap and pre-registered guard weights; add a
  paired log-speedup CI with A/A noise. No mean-speedup promotion.
- Decide the A/A gate estimator with a variance pilot. If the gate switches,
  it is a new manifest field and a new campaign, never a silent change.

## Tests

- Manifest hash/mismatch, missing MDE/K, unknown operator family.
- Split leakage: test workload in a candidate/edit round fails; probe workload
  in the test stage fails; held-out family absent from the edit set.
- Ledger append-only writes, decision/duel join, experience null/reason,
  target-kernel-executed missing, backward compatibility without a campaign.
- Paired analysis: paired delta, wins/regressions, λ, broken fraction, CI;
  a mean-speedup-only promotion is rejected.
- No operator-specific branch in KDA core (review check plus a grep-style
  test over the generic modules).

## C500 evidence

- A campaign with at least two measured operator families/libraries and one
  unseen family held out; K>=3 or 20 paired items; pre-registered MDE; all
  attempted arms and failures recorded; paired CI reported.
- Same-task v11-v12 remains the regression check, not the generalization
  evidence.
- Negative controls: test split used in a candidate round fails; manifest hash
  mutation fails; missing MDE fails; a workspace/evaluator change outside the
  allowlist fails; a KDA operator-specific branch is a review reject.
- Keep/Revise/Reject against split leakage absent, campaign identity machine-
  checked, all attempted arms recorded, paired decision reproducible, at least
  two families measured, unseen family held out, no gate widening, no KDA
  operator branch, no Wiki edit.

Falsifier: if the campaign cannot prevent test/probe leakage, if the manifest
does not bind evaluator/split hashes, or if the paired result is not
reproducible from the ledger, Revise or Reject v13.

## Wiki handoff (v14, planned)

KDA only produces `wiki_candidates.jsonl` / `WIKI_ISSUES.md` and the query
regression set; the Wiki maintainer edits pages. Candidates are mechanism/
principle/pattern units with scope; a case is evidence. `Transferred` requires
a new-scope measurement. The query regression set spans operator families, and
held-out queries use a family not used to author the Wiki change. No
one-page-per-operator and no per-operator schema branch. No Wiki edit in this
round.

## Explicitly out of scope

- New eval repository, per-operator Skill tree, MCTS/RL default, 2x2
  Agent×Wiki milestone, Wiki edits, a second workflow or Candidate database.
  These wait for v13/v14 measurement and the Wiki handoff.
