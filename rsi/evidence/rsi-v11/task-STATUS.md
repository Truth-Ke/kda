# STATUS — mctlass dense GEMM, KDA v11 evaluator-isolation re-run

Date: 2026-12-06. Budget 120 min; blocker policy 20 min. All stages passed on
attempt 1; no blocker was hit.

## Setup

- Workspace: `/mnt2/kezengxiang/inference/kerenl/metax-tasks/cont-opt-mctlass/dense-gemm-v11`
- KDA: `/tmp/kda-v11`, branch `rsi/v11`, commit
  `847293eb8779e2959f7628666bce603de4389138`, clean (`agent_dirty=false` in
  every ledger entry). Read-only; not modified.
- Device: device 2 everywhere (`CUDA_VISIBLE_DEVICES=2`,
  `MACA_VISIBLE_DEVICES=2`). Probe selected physical GPU 2,
  `pci_bus_id 0000:0e:00.0`, UUID `GPU-b83fd396-e736-61bd-08f9-ad8a516a6bef`.
  GPU 0 was never used.
- Probe: `runs/run_000/environment.json`; C500/MXC500, 8 devices,
  MACA 3.8.2.6, KMD 2.15.9, cucc 1.0.0, mx-smi 2.3.4,
  torch 2.10.0+metax3.8.2.2. Environment snapshot sha256
  `5909ca7d1324d332578532d56870b53b9665823504767004e30d9deba707ba38`,
  copied byte-identically into run_001..003 (same hash in every ledger entry).
- Source and candidates carried over unchanged from the v10 pilot. No kernel,
  build-script or workspace-configured file was edited. The only agent-written
  files are `docs/draft.md`, `docs/plan.md`, `STATUS.md`, `KDA_ISSUES.md`,
  `candidates.jsonl`, `benchmark.csv` and `runs/**` (probe, formal rounds, one
  development duel).

## Exact commands

All formal stages use the frozen task.yaml command block (also in
`docs/plan.md`): `kda.py run --platform metax --stage build|validate|benchmark
--device 2 --log-dir runs/$RUN_ID/<stage> --timeout 1800 --task-package
"$TASK_PACKAGE" --workspace-manifest "$WORKSPACE_MANIFEST" --ledger "$LEDGER"
[--expect-json ... --artifact ...] -- bash scripts/build.sh $RUN_ID` /
`bash "$TASK_PACKAGE/eval/validate.sh" $RUN_ID` /
`bash "$TASK_PACKAGE/eval/benchmark.sh" $RUN_ID` with
`--check-benchmark --window-floor-ms 2.0 --require-correctness
runs/$RUN_ID/correctness.json`. Environment values are those in AGENT_TASK.md.

## Rounds

| run | candidate | variant | correctness | main ms (base -> cand) | main speedup | guard speedups | max A/A | clocks | check-benchmark | retries |
|---|---|---|---|---|---|---|---|---|---|---|
| run_001 | candidate_000 | baseline | pass (7 wklds + 5 neg + invariants) | 1.68045 -> 1.67898 | 1.0009 (same-arm) | 0.9994-1.0037 (same-arm) | 0.464% | 1125/1125 boost | pass | 0 |
| run_002 | candidate_001 | fast_fp32out | pass (7 wklds + 5 neg + invariants) | 1.65971 -> 0.92656 | **1.7913** | 1.3869-1.9245 | 0.479% | 1125/1125 boost | pass | 0 |
| run_003 | candidate_002 | fast_bf16_epi | pass (7 wklds + 5 neg + invariants) | 1.68474 -> 1.47974 | 1.1385 | 1.3087-1.7354 | 0.342% | 1125/1125 boost | pass | 0 |

All three correctness documents include the package-held-out workload
`held_out_768` (M=768, N=896, K=768), which passed:
run_001 margin 0.1831, run_002 margin 0.1831, run_003 margin 0.1831
(all < 1.0), plus the reference self-check and the input/repeat invariants.
The declared A/A threshold is 3.0% for every workload (including the held-out
one) in all rounds; no gate was widened. The 2.0 ms window floor held: the
smallest raw window over all formal runs was 2.6368 ms (run_003 held_out), and
all baseline/candidate window arrays are present.

### run_001 (baseline, candidate_000)

- `runs/run_001/{build/manifest.json,correctness.json,benchmark.json}`;
  source `3cc21937...`, binary `326904b2...`.
- Same-arm A/A: main 0.464%, guards 0.069-0.296%, held-out 0.165%; all below
  3.0%. Main 1.67898 vs 1.68045 ms (speedup 1.0009). Note: the held-out
  same-arm speedup was 0.9922 (0.78%) even though its reported A/A was 0.165%
  (see KDA-011-03).
- Build 14.973 s, validate 4.721 s, benchmark 3.317 s (all attempt 1).

### run_002 (candidate_001, fast_fp32out) — final keep

- `runs/run_002/{build/manifest.json,correctness.json,benchmark.json}`;
  source `1aa36c46...`, binary `1ef228b5...`; correctness and benchmark name
  the same binary.
- Correctness: all 7 workloads pass (main margin 0.1915), 5 negatives
  rejected, A/B unchanged and repeat calls bit-equal, reference self-check
  pass. The numerical margins are identical to the baseline's.
- Benchmark: main 0.92656 vs 1.65971 ms = 1.7913x; guard_128 1.9245x,
  guard_160 1.6024x, guard_256 1.4901x, guard_512 1.3869x, guard_1024
  1.4660x; held_out 1.4207x. No guard regresses; the smallest guard gain is
  1.3869x. A/A 0.087-0.479% (all < 3.0%); clocks 1125/1125 MHz boost.
  `--check-benchmark` pass, `--require-correctness` pass.
- Improvement vs baseline: +79% main throughput and +39% to +92% on guards.
  Convergence: the fast fp32-output GEMM plus one RNE conversion launch beats
  the SDK bf16 epilogue even with the extra launch at every shape; the added
  conversion is small relative to the saved epilogue work.
- Build 14.798 s, validate 5.565 s, benchmark 3.613 s (all attempt 1).

### run_003 (candidate_002, fast_bf16_epi) — reject

- `runs/run_003/{build/manifest.json,correctness.json,benchmark.json}`;
  source `25147290...`, binary `8f76b48d...`; same binary in correctness and
  benchmark.
- Correctness: all 7 workloads pass (main margin 0.1915), 5 negatives
  rejected, invariants and reference self-check pass; identical margins.
- Benchmark: main 1.47974 vs 1.68474 ms = 1.1385x; guard_128 1.7354x,
  guard_160 1.4664x, guard_256 1.4695x, guard_512 1.3671x, guard_1024
  1.3087x; held_out 1.3222x. A/A 0.134-0.342%; clocks 1125/1125 boost;
  `--check-benchmark` pass. No guard regression.
- Improvement vs baseline: +14% main and +31% to +74% guards; convergence
  lower than candidate_001: the one-launch fast epilogue removes the slow SDK
  conversion but does not recover the fp32-output path's advantage. Reject:
  correct but not the fastest candidate.
- Build 15.605 s, validate 5.525 s, benchmark 3.369 s (all attempt 1).

## Cross-run comparison and evidence reuse

- The environment probe was reused for all rounds by copying
  `runs/run_000/environment.json` byte-identically; no binary, correctness or
  benchmark artifact was reused between rounds. Each round had a fresh
  build -> validate -> benchmark with its own hashes.
- A cross-run candidate comparison from run_002 vs run_003 alone is not
  valid under the KDA rules (different binaries/processes), even though both
  runs were in boost and the differences are far above A/A. The comparable
  evidence is the in-process three-arm duel `runs/run_dev001/duel.json`
  (development, not formal evidence; 3-arm build, 8 ABBA groups, shared burst
  per workload, floor 2.0 ms, 7 workloads, 3.442 s, exit 0):
  - main: baseline 6.6799 ms/window, candidate_001 3.7125, candidate_002
    5.8721 -> candidate_001 1.799x vs baseline and 1.582x vs candidate_002.
  - guard_128 1.0915x, guard_160 1.0769x, guard_1024 1.1192x,
    held_out_768 1.0546x in favour of candidate_001 vs candidate_002;
    guard_256 (0.9966x) and guard_512 (1.0007x) are ties within noise.
  - candidate_001 is never slower than candidate_002 by more than 0.4% on any
    workload and is 58% faster on the main workload, so the keep decision does
    not depend on cross-process medians.

## Package / evaluator / ledger / allowlist evidence

- Package: `mctlass-dense-gemm-v11` at
  `/mnt2/kezengxiang/inference/kerenl/metax-eval/round-cont-opt/packages/mctlass-dense-gemm`.
  KDA verified the package manifest and evaluator hashes before every one of
  the nine formal stage attempts (all exit 0; no `task package failed`).
  The ledger records: `package_id mctlass-dense-gemm-v11`;
  `task_yaml .../packages/mctlass-dense-gemm/task.yaml`;
  `held_out .../packages/mctlass-dense-gemm/held_out.json`;
  evaluator files `eval/benchmark.sh`, `eval/make_benchmark.py`,
  `eval/validate.py`, `eval/validate.sh`, `reference.py`.
  Aggregate provenance hashes (identical in all 9 entries): evaluator
  `86307ef6c49ad49099ed08122e2572326c69bad0f08a19e3b29cea7530aa2086`,
  KDA tool `3237050075234a387214e128ffd6ffa179ffbd5f6987c87e9860d56ab6259e7b`,
  prompt `c37620a9bf91df6df689bf1f76f6d05c5d23d2c4039b09ae289755d7708d6874`,
  environment `5909ca7d1324d332578532d56870b53b9665823504767004e30d9deba707ba38`.
  Provenance `errors` was empty in every entry. The evaluator contents were
  not read or modified by the agent; no evaluator files were created in the
  workspace.
- External ledger:
  `/mnt2/kezengxiang/inference/kerenl/metax-eval/round-cont-opt/mctlass-v11-ledger/attempts.jsonl`,
  append-only, outside the workspace. It now has exactly 9 lines: build,
  validate and benchmark for run_001/002/003, each attempt 1, exit 0, device
  2, package id `mctlass-dense-gemm-v11`; the benchmark entries carry
  `correctness_gate {pass: true, path: runs/<id>/correctness.json}` and
  `benchmark_check {passed: true, window_floor_ms: 2.0, expected_device: 2}`.
  Total formal stage duration 71.486 s. The development duel was deliberately
  not given `--ledger`, so the external ledger contains formal rounds only.
- Workspace allowlist: every formal stage ran with `--workspace-manifest`; all
  nine passed the boundary check (no "workspace boundary" error). All 13
  frozen baseline files hash-match the manifest after the run
  (`.gitignore`, `AGENT_TASK.md`, `scripts/{build,diagnose,kda_guard}.sh`,
  `src/baseline/dense_gemm.cu`, `src/impl/*.cuh`, `src/runner.cu`,
  `task.yaml`: 0 mismatches). A final development build after all records were
  written (`run_dev002`, package + workspace manifest, no external ledger)
  re-ran the boundary check and exited 0, so the complete final workspace
  state (including `STATUS.md`, `KDA_ISSUES.md`, `candidates.jsonl`,
  `benchmark.csv`, `docs/` and `runs/`) is inside the package allowlist. New
  files stayed inside package-allowlisted paths; generated build/profile
  outputs stay under `runs/` and are not part of the frozen input set.
- Correctness gate: each benchmark stage used `--require-correctness`; the
  ledger records the gate as passed for all three rounds. Held-out was
  validated and benchmarked in every round and never used to choose edits.
- Profiles: none requested; this was a correctness/benchmark re-run and the
  documented mcProfiler situation (manual_required) did not change. No
  profiler evidence is claimed.

## Final decision

- **Keep candidate_001 (`fast_fp32out`)**: correct on all 7 workloads
  including the held-out shape, all 5 negatives rejected, invariants hold,
  main 1.791x faster than the library baseline, every guard faster by
  1.387x-1.925x (no 3% regression), A/A below the frozen 3.0% gate, clocks in
  boost, `--check-benchmark` pass, and the in-process duel confirms it is the
  fastest correct candidate (1.582x faster than candidate_002 on main, ties at
  worst on the guards).
- **Reject candidate_002 (`fast_bf16_epi`)**: correct and faster than the
  baseline, but slower than candidate_001 everywhere that matters; kept as
  evaluated evidence, not promoted.
- **Baseline (candidate_000)** recorded in run_001; it is the reference, not a
  promoted candidate.

## Improvement / convergence / regression summary

- Improvement: baseline 1.680 ms -> candidate_001 0.927 ms on main (1.79x);
  candidate_002 1.480 ms (1.14x). All guard medians improve for both
  candidates; no guard regressed beyond 3% (in fact none regressed at all).
- Convergence: candidate_001 converges above candidate_002 on main and on 5
  of 7 workloads; the two are tied on guard_256/guard_512 within noise. The
  fp32-output-plus-conversion shape is the better one on this C500/SDK.
- Regression: only the same-arm held-out reading of run_001 (0.9922) is
  outside its reported A/A estimate, still within the 3% gate; this is a
  metric-definition observation, not a candidate regression.

## Wall-clock / tokens

- Probe start to the last formal stage: 4 min 22 s; formal stage time 71.5 s
  (build ~15 s, validate ~5 s, benchmark ~3.4 s per round). Development
  all-arm build 16.2 s + duel 3.5 s; final boundary-recheck build 14.3 s.
  Probe start to the end of the final verification suite: 5 min 42 s.
- Token usage is not exposed to the agent in this harness; no KDA field
  records it. Stage durations are in each `attempts.jsonl` and the ledger.

## Post-run verification (sanity suite)

- `kda.py check-benchmark --benchmark runs/run_00X/benchmark.json
  --window-floor-ms 2.0 --device 2 --task-package "$TASK_PACKAGE"` re-ran on
  all three archived documents: exit 0, `passed: true`, no problems.
- Hash chain verified for all rounds: `source.sha256`/`binary.sha256` equal
  the manifest; the measured `build/runner` hashes to `binary.sha256`;
  `correctness.json` and `benchmark.json` name those source/binary hashes;
  `correctness_binary_sha256` equals `binary_sha256`; every speedup matches
  baseline/candidate medians within 1%; every window is >= 2.0 ms; every
  timed-region clock is >= 900 MHz.
- `candidates.jsonl` parses (3 records) and `benchmark.csv` parses
  (21 formal rows, expected header); the external ledger still has exactly
  9 formal entries; no evaluator file was created in the workspace.
- Acceptance re-read against `task.yaml` and AGENT_TASK.md: three formal
  rounds, correctness + benchmark for every round, no widened gate, final
  keep is the fastest correct candidate, report and issue log written.

## Diagnosis quality

No stage failed, so no failure diagnosis was needed. The only anomaly was the
run_001 same-arm held-out reading (speedup 0.9922 with reported A/A 0.165%);
it was diagnosed as the A/A-metric/speedup definition mismatch (KDA-011-03),
not as a kernel or hardware failure. The run_002/run_003 kernel differences
were explained by the measured epilogue behavior: candidate_001 (fp32 output
plus one RNE conversion launch) beats candidate_002 (one-launch fast bf16
epilogue) by 1.58x on main in the in-process duel, which is consistent with
the formal rounds and was confirmed before promoting.

## Blockers

None. No stage retried, no gate failed, no environment or profiling blocker
was encountered.

## KDA-level observations

1. Evaluator isolation worked as designed: package hashes, external ledger,
   workspace allowlist, correctness gate and held-out workload were enforced
   on all nine formal stages without agent-visible evaluator content.
2. The v11 freeze order is ceremonial for a carried-over workspace (source
   predates the drafted plan); KDA-011-01.
3. The external ledger is not self-describing about run id/formality
   (KDA-011-02).
4. A/A metric and speedup are different statistics; baseline-vs-baseline
   held-out reported A/A 0.165% with a 0.9922 speedup (KDA-011-03).
5. The final keep/reject decision needs a cross-binary in-process duel, which
   KDA v11 has no first-class stage/evidence schema for; the decisive duel is
   dev-only (KDA-011-04).
6. Nine long command invocations are copied by hand from task.yaml; no helper
   expands them (KDA-011-05).
7. No wall-clock/token accounting (KDA-011-06).
8. No check-only workspace-boundary command; a dev stage was used to re-check
   the final state (KDA-011-07).
9. Per-file package evaluator hashes are verified but not surfaced in the
   ledger; the agent is forbidden to read the package, so it can report only
   the aggregate hash (KDA-011-08).

This exposed systemic KDA problem X; the next KDA change should be Y. X is
the missing first-class, hash-chained cross-binary candidate comparison: the
v11 evidence chain proves each single candidate round is valid, but the
task's final "fastest correct candidate" decision (candidate_001 vs
candidate_002, different binaries) falls outside the declared formal evidence
and survives only as a development duel. Y is an incumbent-duel
stage/evidence schema (same-process ABBA, shared burst, both source/binary
hashes, A/A, declared JSON and ledger entry) required in the promotion record
whenever the kept candidate's benchmark run differs from the baseline run.
