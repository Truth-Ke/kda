# mctlass dense GEMM — v12 same-task run status

Harness execution of the frozen `task.yaml` commands on C500 GPU 2. Source,
baseline and candidates are the same as the v10/v11 mctlass fixture; the v12
change is KDA's formal incumbent-duel stage/evidence. This is a regression
check for KDA, not an agent optimization loop and not evidence of
cross-operator generalization.

## Formal rounds

| Run | Candidate | Correctness | Main speedup | Legacy A/A max | Arm-median A/A max | Clocks |
|---|---|---|---|---|---|---|
| run_001 | candidate_000 | 7/7 incl held-out | 1.0006x | 0.199% | 0.212% | 1125/1125 boost |
| run_002 | candidate_001 | 7/7 incl held-out | 1.7835x | 0.359% | 0.230% | 1125/1125 boost |
| run_003 | candidate_002 | 7/7 incl held-out | 1.1308x | 0.251% | 0.229% | 1125/1125 boost |

Every round passes `--check-benchmark --task-package`, the frozen window floor
(>= 2.0 ms), the A/A gate (3.0%) and the correctness negatives. Candidate_001
and candidate_002 have the same source/binary hashes as the v11 run.

## Formal duels

| Duel | Incumbent | Candidate | Official wins/regressions/ties | Broken | Weighted delta | Decision |
|---|---|---|---|---|---|---|
| run_004 | candidate_000 | candidate_001 | 6/0/0 | 0.000 | +37.57% | candidate |
| run_005 | candidate_001 | candidate_002 | 2/1/3 | 0.167 | -11.13% | incumbent |

Both `duel.json` documents pass `--check-duel`. The final keep is now a
formal, hash-chained package artifact rather than the v11 dev-only duel.

## Boundary and ledger

- Package `metax-eval/round-cont-opt/packages/mctlass-dense-gemm-v12`;
  workspace allowlist 0 violations; no evaluator file in the workspace.
- External ledger 13 formal entries: 12 successful, one preserved failed
  `run_004/duel` attempt (exit 6). The fixture `eval/duel.sh` used the default
  guard log name `duel` instead of `duel_log`; the attempt remains under
  `runs/run_004/duel_log/attempts/attempt_001/` and in the ledger. The driver
  was fixed; attempt 2 passed. The benchmark evaluator bytes and task.yaml
  hash are unchanged; only `eval/duel.sh` changed.
- `agent_commit=7f3fcd2`, `agent_dirty=false`; package/task/held-out/per-file
  evaluator hashes are in every ledger entry.

## Final keep

Keep candidate_001 (correct, fastest, formal duel run_004 candidate decision;
run_005 defends it against candidate_002). Reject candidate_002 (correct but
slower on main; formal duel run_005 incumbent decision).

## KDA-level observations

- The formal duel stage worked end-to-end; the checker rejected all seven
  check-only negative controls (same_process, missing weight, A/A over
  threshold, lambda mismatch, package mismatch, broken fraction over cap,
  workspace added file).
- One retry came from a package-fixture guard-name mismatch, not from KDA
  core; it is preserved and excluded from positive evidence.
- The benchmark A/A gate remains the legacy statistic; the benchmark records
  `aa_arm_median_pct` and the duel uses the arm-median half-split estimator.
- The external ledger `attempt_dir` is workspace-relative; an absolute path
  or explicit workspace root would be clearer.
- Tokens are not instrumented by the KDA CLI; only stage wall time is
  recorded. Treat the v12 wall time as harness execution, not agent work.

This exposed systemic KDA problem: one formal pair decision does not make a
campaign's split/promotion trustworthy across operators. The next KDA change
should be v13: campaign manifest, probe/validation/held-out-test split across
at least two operator families plus one unseen family, K>=3 or 20 paired
items with a pre-registered MDE, and an append-only issue/decision/experience
ledger.

No Wiki file was edited. No benchmark gate, tolerance or floor was widened.
