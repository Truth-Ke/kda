# RSI v12 — a formal incumbent-duel stage and evidence schema

Status: implemented on branch `rsi/v12` from `rsi/v11` at `e4ae501`; code
commit `7f3fcd2`; docs/evidence `c0e2ef3`; v13 plan `e49befd`;
hash-history note `f3d133b`; 159 unit tests pass. Validated on C500 with the same
mctlass dense-GEMM task: three formal rounds and two formal duels, correctness
and gates held, candidate_001 kept. The change is one evidence boundary; no
benchmark gate, tolerance, floor or clock rule was widened.

## Inputs

- v11 residual KDA-011-04: the decisive candidate_001-vs-candidate_002
  comparison was a dev-only `run_dev001/duel.json`, not a formal hash-chained
  artifact.
- Second deep research: paired promotion gate (per-workload candidate-vs-
  incumbent deltas, wins/regressions, λ regression pricing, broken-fraction
  cap, pre-registered guard weights); observation completeness (ledger
  `run_id`/`formal`, A/A-vs-speedup statistic, check-only boundary, per-file
  package hashes).
- v12 request and the generalization constraint: KDA mechanisms must be
  operator-neutral; mctlass is a fixture; the same-task run is a regression
  check, not evidence of generalization.

## Problem

A formal benchmark document compares one arm to the baseline inside one
binary. A cross-binary candidate decision (candidate_001 vs candidate_002)
therefore needs an in-process duel, and v11 had no stage or schema for it.
The decisive keep was supported by a development result outside the external
ledger. The attempt ledger also lacked `run_id`/`formal`, surfaced evaluator
file paths but not their hashes, and had no check-only workspace command.
The v11 A/A gate uses a within-pair window statistic while speedup uses arm
medians, so the two numbers measure different things.

## Change

`kda.py` gains a first-class `duel` stage and a generic evidence checker:

- `run --stage duel --check-duel --expect-json runs/<id>/duel.json` requires
  a task package, executes the package-owned duel driver, validates the
  declared document against the frozen package contract, writes
  `duel_check.json`, and records `duel_check` in the attempt ledger.
- `check-duel --duel ... --task-package ... [--workspace]` is the check-only
  form. `check-workspace --task-package ... --workspace ...` exposes the
  mechanical allowlist without a stage.
- The document is operator-neutral: package/task identity, candidate and
  incumbent ids, the shared all-arm source/binary hashes, each arm's formal
  source/binary hashes, per-workload medians, per-group paired deltas, the
  paired delta, winner, A/A, guard weight and official flag, a pre-registered
  policy and a summary. The checker recomputes winners, official wins/
  regressions, the broken fraction, the weighted delta and the decision; it
  rejects a document that disagrees with the policy, the package, the device,
  the frozen A/A threshold or the `same_process`/`same_binary` invariants.
- `duel_evidence.py` contains no operator, shape, tolerance or library
  knowledge. Shapes, tolerances and the promotion policy stay in the package
  `task.yaml`; the v12 mctlass package is only a fixture.
- The attempt ledger now records `run_id`, `formal`, the package manifest/
  task.yaml/held-out hashes and every evaluator file hash. `duel_check.json`
  joins the attempt-scoped files, so a failed duel attempt is preserved.
- The v12 package benchmark driver also records `aa_arm_median_pct` (the same
  arm-median half-split estimator used by the duel) alongside the frozen
  legacy `aa_measured_pct`; the benchmark gate still uses the frozen legacy
  statistic. This is observation, not a gate change.

## Tests

`python3 -m unittest discover -s tests`: 159 tests, OK (v11 had 143). New
coverage: valid/invalid duel documents, same_process, broken-fraction cap,
official-minimum, missing guard weight, A/A above threshold, policy and
package mismatches, device mismatch, paired-delta consistency, `check-duel`,
`check-workspace`, `--check-duel` stage restrictions, failed-attempt
preservation, promotion-policy validation and ledger `run_id`/`formal`/
per-file hashes. The no-package v10/v11 CLI path remains covered.

## C500 evidence

Package `metax-eval/round-cont-opt/packages/mctlass-dense-gemm-v12` (seven
evaluator files plus task.yaml/held-out hashes); workspace
`metax-tasks/cont-opt-mctlass/dense-gemm-v12`, GPU 2, same source/candidates
as v10/v11. External ledger
`metax-eval/round-cont-opt/mctlass-v12-ledger/attempts.jsonl`; evidence copies
under `docs/evidence/rsi-v12/`.

Positive re-run: `run_001` baseline, `run_002` candidate_001, `run_003`
candidate_002; correctness 7/7 including `held_out_768`; all three benchmark
checks pass; clocks 1125/1125 MHz boost; main legacy A/A max 0.359% and
arm-median A/A max 0.229% (frozen gate 3.0%); windows >= 2.0 ms. Candidate_001
main 1.7835x; candidate_002 main 1.1308x. The same candidate_001 source/binary
as v11 (`1aa36c46…`/`1ef228b5…`) and the same candidate_002 source/binary as
v11 (`25147290…`/`8f76b48d…`) were rebuilt and re-measured.

Formal duels (one all-arm binary, one process, 8 ABBA groups, floor 2.0 ms):

| Duel | Incumbent | Candidate | Official wins/regressions/ties | Broken fraction | Weighted delta | Decision |
|---|---|---|---|---|---|---|
| `run_004` | candidate_000 | candidate_001 | 6/0/0 | 0.000 | +37.57% | candidate |
| `run_005` | candidate_001 | candidate_002 | 2/1/3 | 0.167 | −11.13% | incumbent |

Duel `run_004` main paired delta +43.99%, every official guard +27.0% to
+47.2%; duel `run_005` main −56.60%, candidate_002 wins only guard_256/512
(+14.95%/+16.82%), guard_128/160/1024 are ties within the pre-registered 3%
tie band. The formal duel therefore reproduces the v11 dev-duel keep: the
final candidate_001 decision no longer depends on a dev-only artifact. The
duel clocks are 428/1066 MHz (idle/boost) and 750/1066 MHz (intermediate/
boost); the after sample is required to be boost.

Ledger: 13 formal entries, 12 successful, one preserved failed attempt
(`run_004/duel` attempt 1, exit 6). `agent_commit=7f3fcd2`, `agent_dirty=false`,
seven per-file evaluator hashes, task_yaml `6f7627…`, held-out `3f647f…`.
The failed attempt is a real fixture bug: the new `duel.sh` called
`require_kda_stage duel` with the default log name `duel`, while the stage log
directory is `duel_log`; the guard exited 6 before writing the document. The
attempt and its missing-artifact record are preserved; the driver was fixed to
pass `duel_log`; attempt 2 succeeded. The benchmark evaluator files are
byte-identical between the two package manifests; only `eval/duel.sh` changed
(`b958d5…` → `3ae02e…`). Package manifest `9da24d…` covers the three formal
rounds and the all-arm build; `467465…` covers the successful duel attempts;
task.yaml `6f7627…` and held-out `3f647f…` are identical in both. The failed
attempt is not cited as positive evidence.

C500 negative controls (check-only, no GPU compute), all exit 5:
`same_process=false`, missing guard weight, A/A above the frozen threshold,
policy λ mismatch, package-id mismatch, broken fraction over the cap with a
candidate decision, and a workspace file added outside the allowlist. A valid
`check-duel` returns 0 for both duels; `check-benchmark --task-package` returns
0 for `run_002`; `check-workspace` returns 0 for the formal workspace.

## v11 vs v12 (same task/source/conditions)

| Item | v11 `847293e` | v12 `7f3fcd2` |
|---|---|---|
| Formal stages / retries | 9/9, 0 | 12/12 successful + 1 failed duel attempt preserved |
| Correctness | 7 workloads incl held-out | 7 workloads incl held-out |
| candidate_001 main | 1.7913x, kept | 1.7835x, kept |
| candidate_002 main | 1.1385x, rejected | 1.1308x, rejected |
| Max legacy A/A | 0.479% | 0.359% |
| Cross-binary promotion | dev `run_dev001/duel.json` | formal `run_004`/`run_005` duel documents, checker-gated |
| Ledger identity | 9 entries; package id/hash; no run_id/formal | 13 entries; run_id/formal; manifest/task/held-out/per-file evaluator hashes |
| A/A statistic | gate statistic only | gate statistic plus arm-median half-split recorded; duel uses the arm-median estimator |
| Boundary check | stage-time only | `check-workspace` check-only command |
| Manual patch | none; dev duel | one fixture `duel.sh` guard-name fix, failed attempt preserved |
| Time/tokens | 7.13 min / 160,316 (agent run; source reused) | 99.4 s total stage wall; tokens not instrumented (harness execution) |

The kept candidate_001 has identical v11/v12 source and binary hashes, so the
benchmark comparison is a clean same-artifact re-measurement; the small speed
difference is descriptive noise, not a KDA effect. Candidate_002 also has the
same source/binary as v11. The KDA-level improvement is the formal duel
artifact, the stronger ledger identity and the check-only commands, not a
kernel speedup.

## Generalization boundary

The code diff contains no operator-specific branch: `duel_evidence.py` checks
contract fields, and `task_package.py` derives workload names and weights from
the package. The mctlass package supplies shapes, tolerances and the promotion
policy; it is a fixture. The same-task v11-v12 run is a regression check for
the new mechanism; it does not show that the schema transfers to another
operator family. v13 must cover at least two operator families/libraries and
reserve an unseen family for held-out evaluation, with splits by family/
shape/dtype/library/chip/SDK and pre-registered MDE.

## Verdict

**Keep v12.** The formal duel is machine-checked on the same task, the
decisive cross-binary decision is now a hash-chained package artifact, the
checker rejects all seven negative controls, the external ledger carries
run_id/formal and per-file package hashes, and the same candidate binaries
reproduce the v11 keep. The one retry is a real fixture-driver bug fixed
inside the package; its failed attempt is preserved and excluded from positive
evidence. The benchmark gate was not widened.

Falsifier for a future revision/reject: if a valid document were accepted with
a candidate decision while the broken fraction exceeds the cap, if the duel
checker could not distinguish the two formal duels from tampered documents, if
the formal duel disagreed with the same-binary per-round benchmark on the
decisive pair, or if the new schema required operator-specific code. None
occurred here.

## Residual and next change

- **v13:** campaign manifest; probe/validation/held-out test split across at
  least two operator families and one unseen family; K>=3 or 20 paired items
  with pre-registered MDE; unified issue/decision ledger; experience schema
  (`wiki_query`, `pages_hit`, `used/miss/wrong`, `target_kernel_executed`,
  wall/token, manual_patch).
- The benchmark A/A gate still uses the legacy statistic; the duel records the
  arm-median half-split estimator. v13 should either switch the gate with a
  variance pilot or keep both with an explicit estimator field.
- The external ledger `attempt_dir` is workspace-relative; record an absolute
  path or a workspace-relative path with an explicit root.
- The duel schema is one candidate-vs-incumbent pair per document; a
  campaign-level final selector across pairs is v13 work.
- No profiler evidence was needed. Wiki write-back remains a separate reviewed
  step; no Wiki file was edited.

## Boundaries

No benchmark gate, tolerance, floor, clock rule or existing evidence schema
was widened. No Wiki file, round-10 workspace or main-worktree prompt hunk was
touched. The v12 branch is reversible: without `--stage duel`/`--check-duel`,
the v11 CLI behavior is unchanged (tested).
