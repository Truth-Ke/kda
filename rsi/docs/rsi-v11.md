# RSI v11 — evaluator isolation in a harness-owned task package

Status: implemented on branch `rsi/v11` from `rsi/v10` at `b680c3f`; code
commit `847293e`; 143 unit tests pass. Validated on C500 with the
mctlass dense-GEMM task: 9/9 formal stages, correctness and gates held,
candidate_001 kept. The change is one scaffold boundary; no benchmark gate,
tolerance or evidence schema was widened.

## Inputs

- Second deep research `RSI_KDA_RESEARCH_2.md` (evaluator isolation P0;
  observation completeness; paired promotion; repeated held-out A/B).
- `SKILLHONE_SYNTHESIS.md` (Skill/Eval boundary, decision history; only the
  evidence boundary is borrowed, not the Node/SQLite/web framework).
- Four-task A/B (`round-kda-v8-ab/REPORT.md`): evaluator bytes differ across
  arms; `ab_guard` covered only part of the evaluator.
- Multi-library pilot (`round-cont-opt/OBSERVATIONS.md`): mctlass `ab_guard`
  4 files; mcoplib KDA-4; both tasks re-implemented frozen-contract checks.

## Problem

The task agent could author the reference, validate/benchmark scripts and the
timer, and the attempt provenance did not pin them. The A/B freeze protected
within-arm bytes but not evaluator identity; the pilot showed helper scripts
outside the freeze and the task reference/timer absent from the attempt
ledger. Cross-arm comparisons therefore used agent-authored evaluators, and a
task could pass with a modified contract. Observation/log-dir issues are the
same class: the agent can destroy or mis-bind the evidence.

## Change

`kda.py run` and `check-benchmark` gain a harness-owned task-package boundary:

- `--task-package DIR` verifies `package.json` hashes for the read-only
  `task.yaml`, evaluator files and optional `held_out.json`, refuses a package
  inside the workspace, exports `KDA_TASK_PACKAGE`/`KDA_WORKSPACE`, and records
  the package id/paths/hashes in the attempt ledger.
- `--workspace-manifest JSON` plus the package allowlist refuse a stage when a
  workspace file outside the allowed paths changed/added/deleted. The agent
  can write kernel/build, runs, docs and records; the evaluator is outside.
- `--ledger PATH` appends the attempt record to a harness-owned file outside
  the workspace; the local `attempts.jsonl` remains for debugging.
- `--require-correctness runs/<id>/correctness.json` on the benchmark stage
  refuses a missing or failing correctness document before running the
  benchmark (fast_p: correct AND valid benchmark).
- `--check-benchmark --task-package` checks the document against the package
  `benchmark.ab_frozen`: per-workload A/A thresholds, ABBA groups, burst
  target, window floor and the full frozen workload set, including the
  package-held-out shape.
- The package `held_out.json` is evaluated once by the package validate and
  benchmark drivers; it is not in the agent workspace and is not used to
  choose edits.

The package evaluator is unchanged from the v10 task; only its location and
ownership changed. The package manifest and the external ledger are the
acceptance record; `evaluator.lock.json` is no longer the sole proof.

## Tests

`python3 -m unittest discover -s tests`: 143 tests, OK. New/extended tests
cover package hash/contract loading, package inside workspace rejection,
workspace allowlist changes, external ledger, `--require-correctness=true/
false`, task-contract workload/threshold/group/burst/floor mismatches, and
the backward-compatible no-package path.

## C500 evidence

Package: `metax-eval/round-cont-opt/packages/mctlass-dense-gemm` (five
evaluator files plus task.yaml/held_out hashes). Workspace:
`metax-tasks/cont-opt-mctlass/dense-gemm-v11`, GPU 2, same source/candidates
as the v10 pilot. External ledger:
`metax-eval/round-cont-opt/mctlass-v11-ledger/attempts.jsonl`.

Positive re-run: three formal rounds, 9/9 stages exit 0, zero retries,
correctness 7/7 workloads including `held_out_768`, held-out speedup reported
but not used for selection. Candidate_001 (fast_fp32out) kept at 1.7913x main;
candidate_002 (fast_bf16_epi) rejected at 1.1385x; every guard above 1.0 in
the kept round; A/A <= 0.479%; clocks 1125/1125 MHz; windows >= 2.0 ms;
`--check-benchmark --task-package` pass; external ledger has exactly 9 formal
entries with `agent_commit=847293e`, `agent_dirty=false`, package id,
evaluator hash, correctness gate and benchmark check. Workspace allowlist: 0
violations; 13 frozen files unchanged; no evaluator file in the workspace.

Negative controls on C500 (no GPU compute): a benchmark with
`abba_groups=4` fails the package checker (exit 5, "4 != frozen 8"); a
`--require-correctness` document with `pass=false` fails before the stage
(exit 5); a package evaluator hash mutation fails package loading (exit 2).
The external ledger is unchanged by the negative controls.

Development note: an early preflight used a malformed workload string
(missing K for three guards), the runner rejected it, and the clock handshake
waited; the package script was corrected and the clean workspace regenerated
before any formal run. The failed preflight is not cited as evidence.

## v10 vs v11 (same task/source/conditions)

| Item | v10 `b680c3f` | v11 `847293e` |
|---|---|---|
| Formal stages / retries | 9/9, 0 | 9/9, 0 |
| Correctness | 6 workloads, pass | 7 including held-out, pass |
| candidate_001 main | 1.7807x, kept | 1.7913x, kept |
| candidate_002 main | 1.0147x, rejected | 1.1385x, rejected |
| Max A/A | 0.534% | 0.479% |
| Evaluator identity | guard 4 files; helpers outside | package 5 files hashed in every attempt |
| Observation boundary | task-side checker; no external ledger/allowlist/gate | external ledger, allowlist, correctness gate, held-out |
| Manual evaluator patch | task-side `make_benchmark.py`; dev duel | none; dev duel still required |
| Time/tokens | 35.2 min / 285,668 | 7.13 min / 160,316 (source reused; not kernel work) |

Kernel speed is descriptive: the kept candidate_001 has identical v10/v11
source and binary hashes (`1aa36c46…`/`1ef228b5…`). Candidate_002 has the same
source hash (`25147290…`) but a different binary
(v10 `3148b39a…`, v11 `8f76b48d…`); its speed comparison is descriptive. The
KDA-level improvement is the evaluator/observation boundary and the
disappearance of the task-side checker. Correctness and gates held; no
retries were added.

## Residual and next change

- **v12 first:** first-class hash-chained incumbent-duel stage/evidence for
  cross-binary promotion. The v11 keep decision still relies on
  `runs/run_dev001/duel.json`; the formal per-round evidence is valid in
  isolation but does not compare candidate_001 and candidate_002.
- **Observation completeness:** external ledger lacks `run_id`/`formal`;
  A/A is a group-median noise statistic while speedup uses arm medians
  (baseline-vs-baseline held-out: A/A 0.165%, speedup 0.9922); no check-only
  workspace-boundary command; per-file package hashes are verified but not
  surfaced; carried-over workspaces make freeze order ceremonial.
- **Full P0 split:** probe/pr_val/test pools and evaluator repository outside
  the workspace remain the larger v12/v13 step.
- Operational: long frozen command blocks are copied by hand; no wall/token
  accounting.

## Boundaries

No benchmark gate, tolerance, floor, clock rule or evidence schema was
widened. No Wiki file, round-10 workspace or main-worktree prompt hunk was
touched. The v11 branch is reversible: without `--task-package`, the v10 CLI
behavior is unchanged (tested).
