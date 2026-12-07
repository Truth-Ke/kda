# KDA_ISSUES — v11 evaluator-isolation probe (mctlass dense GEMM)

Recorded while running the three formal rounds and the cross-run decision.
Evidence paths refer to this workspace.

## KDA-011-01 — Freeze order is ceremonial on a carried-over workspace

The v11 workflow requires `docs/draft.md` before the first operator source file
and `docs/plan.md` before the first candidate benchmark. This re-run starts
with the v10 source tree already present; the agent can only write the draft
and plan after the kernels exist, so the freeze order is unobservable and
unverifiable. KDA v11 records nothing about a workspace's provenance (prior
run, prior commit, carried-over sources). A `carried_from` workspace field and
an explicit statement of which freeze rules a carried-over workspace waives
would make the freeze auditable. Observed: `docs/draft.md` and `docs/plan.md`
written after `src/` existed; all formal stages still accepted them.

## KDA-011-02 — External ledger entries are not self-describing about run/formality

`attempts.jsonl` entries carry `attempt`, `stage`, `command`, `started_at`,
`ended_at`, `duration_s`, `exit_code`, `timed_out`, `artifacts_ok`,
`provenance`, `declared`, `attempt_dir`, `device`, `task_package`,
`correctness_gate` and `benchmark_check`, but no `run_id` and no
`formal`/`development` flag. The run id is only implicit in `attempt_dir`
(`runs/<run_id>/...`). If a development run is given `--ledger`, it is
indistinguishable from a formal round except by parsing the path. This probe
deliberately omitted `--ledger` on `run_dev001` so the external ledger holds
only the 9 formal entries; a consumer cannot tell that from the ledger itself.
An explicit `run_id` and a `formal: true|false` field would make the ledger
self-describing and protect RSI accounting.

## KDA-011-03 — A/A statistic and speedup are different quantities

`aa_measured_pct` is the median across ABBA groups of the per-group same-arm
percent difference, reported as the larger arm median. `speedup` is the ratio
of arm medians. They are not the same statistic and can disagree
substantially. In run_001 (baseline vs baseline) the held-out workload
reported `aa_measured_pct = 0.165%` while `speedup = 0.9922` (a 0.78%
same-arm bias at the medians, ~4.7x the reported A/A). The checker gates only
`aa_measured_pct <= aa_threshold_pct`; it does not check
`|same_arm_speedup - 1|` against the threshold. A real candidate with a 2.9%
median bias and a low group-median A/A could therefore pass as a 3% win. The
fix is to derive the A/A estimate from the same arm-median ratio used for
speedup (or record an `aa_speedup_pct` and gate on it) so the noise gate
measures the quantity the decision uses.

## KDA-011-04 — No first-class incumbent duel / cross-binary promotion evidence

The contract's acceptance rule is "keep the fastest correct candidate", but
each formal round benchmarks one candidate against the baseline in its own
binary and process. KDA v11 offers no stage or evidence schema for comparing
two candidates in one process: `benchmark_evidence.py` accepts an optional
top-level `duel` object inside a benchmark document, but the formal benchmark
is produced per run with one candidate arm, and the task-local runner's `duel`
mode is development-only. In this probe the decisive evidence
(`runs/run_dev001/duel.json`: baseline/cand1/cand2 in one process, 8 ABBA
groups, shared burst, floor 2.0 ms) is not declared with `--expect-json`, is
not hash-chained to both candidate binaries, and is not in the external
ledger. The next KDA change should add a `duel` stage (or a benchmark
`--incumbent` arm) producing a declared JSON with both source/binary hashes,
same-process ABBA windows, shared burst, A/A and clocks, and require it in the
promotion record when the kept candidate's benchmark run differs from the
baseline run.

## KDA-011-05 — Long frozen command blocks are copied by hand

Each formal round needs three `kda.py run` invocations with 8-12 flags. The
task prompt says the `commands` block is shell text expanded by the caller, so
the agent reconstructs every invocation manually. A single flag typo is a
usage error or, worse, a silently different gate. (During this run a
`WINDOW_FLOOR_MS` typo was caught before submission; no stage was affected.)
A `kda.py stage --task-yaml task.yaml --stage build --run-id ...` helper that
expands the frozen command block and validates its flags would remove this
friction without moving the contract out of the task.

## KDA-011-06 — No wall-clock or token accounting

An RSI Evaluate run is asked to record time and tokens per round. The KDA
ledger records per-stage durations (here 71.486 s total for 9 stages) but no
round wall-clock start/end and no token usage; the agent cannot observe its
own token counts from inside the session. A `runs/<id>/round.json` with
start/end epochs and an optional harness-supplied token counter would make the
RSI cost metric machine-readable.

## KDA-011-07 — No check-only workspace-boundary command

The allowlist is enforced only as a side effect of `kda.py run`. After the
last formal stage the agent still writes `STATUS.md`, `KDA_ISSUES.md`,
`candidates.jsonl` and `benchmark.csv`, so the final workspace state is not
checked unless another stage is launched. This probe used a final development
build (`run_dev002`, no `--ledger`) as a read-only proxy check. A
`kda.py check-workspace --task-package ... --workspace-manifest ...`
subcommand would let an agent prove final compliance without generating
extra build artifacts.

## KDA-011-08 — Verified package hashes are not surfaced per file

The task asks the agent to record package/evaluator hashes, but the agent is
forbidden to read package evaluator files. The ledger records `package_id`,
paths and one aggregate `evaluator_sha256` (`86307ef6...` over the KDA tool
files plus the five package evaluator files); the per-file sha256 map lives in
`package.json`, which is evaluator-isolation-relevant and which the agent
should not read. KDA already verifies each per-file hash; recording the
verified map in the ledger (or exposing it through a read-only summary) would
satisfy the evidence request without breaking isolation.

## Non-issues observed

- The package's benchmark appended the held-out workload (`held_out_768`) to
  the declared workload set and the checker's frozen-workload set matched it;
  no agent-side workload list had to be edited.
- The validate and benchmark scripts are package-owned and were invoked
  exactly as task.yaml specifies; no evaluator file was read or created in the
  workspace.
- The clock handshake worked in all three formal benchmark stages: both
  timed-region samples were 1125 MHz boost on every workload, and the external
  `kda.py clock --wait-for/--release` flow returned exit 0.

## Diagnosis quality

No stage failed. The only anomaly was run_001's same-arm held-out reading
(speedup 0.9922 vs reported A/A 0.165%), diagnosed as the metric-definition
mismatch in KDA-011-03 rather than a kernel or hardware issue. The
candidate_001 vs candidate_002 difference was diagnosed with the in-process
duel (1.58x on main) before promotion; no profiler evidence was needed or
claimed.

## Manual patches

None. No kernel source, build script or workspace-frozen file was modified;
there was no build fix. All 13 frozen files hash-match the workspace manifest.

This exposed systemic KDA problem X; the next KDA change should be Y. X is
the missing first-class, hash-chained cross-binary candidate comparison: each
formal round is valid in isolation, but the final "fastest correct candidate"
decision between candidate_001 and candidate_002 (different binaries) is not
part of the declared, hash-chained evidence and survives only as development
evidence (KDA-011-04). Y is an incumbent-duel stage/evidence schema
(same-process ABBA, shared burst, both source/binary hashes, A/A, declared
JSON and ledger entry) required for promotion whenever the kept candidate's
benchmark run differs from the baseline run.
