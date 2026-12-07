# RSI v16 evidence index

Campaign `rsi-v16-continuous-2`; frozen manifest `90f3f31b49f74384efb42f527a74d426025e253d767554657e62fe2387bc196e`; freeze record `59e2b59c0d4f5c2d160470025b1c495cd282c6763ec71c5431ba0037c20dc338`; split `566d297adb57faf2742f9cc8e70e106e16380fcc952c20f037ac1733d655c8b8`; campaign code `803c850129e498177e5c48a9669a4cc8ee1bae54`; Wiki commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`.
The live campaign is at `metax-eval/round-cont-opt/campaign-v16/`; the workspaces are under `metax-tasks/v16/` (outside this repo).
The first freeze (`rsi-v16-continuous`, manifest `f48d488d…`) is preserved as `superseded-freeze1-*.{yaml,json}`; it omitted the block-sparse validation extras and was superseded before the measured selection. Every formal stage was rerun under the final freeze.

## Experiment loop (diagnosis to outcome)

| Diagnosis | Experiment | Cause | Outcome |
|---|---|---|---|
| bs-largeregression-v16 | chunk-sweep | block scheduling overhead | refuted |
| bs-largeregression-v16 | occupancy-sweep | SM occupancy | refuted |
| bs-largeregression-v16 | bandwidth-peak | memory bandwidth saturation | refuted |
| bs-largeregression-v16 | arithmetic-step | per-element integer division | refuted |

The cold-clock chunk sweep is preserved as a non-positive attempt; a boost-clock rerun inverted its conclusion, so the challenger came from the arithmetic experiment's per-workload gains. The checked ledger is `experiments_check.json`.

## Measured families

| Family | run_001 | run_002 | run_003 | Selection | Campaign duel |
|---|---|---|---|---|---|
| mctlass | 1.0000x | 1.7896x | 1.1389x | candidate_001 | 6 wins / 0 regressions, weighted +37.77% |
| mcoplib | 1.0000x | 0.9979x | 1.1097x | candidate_002 | 2 wins / 0 regressions, weighted +5.66% |
| mcflashinfer-block-sparse-offsets | 1.5964x | 1.7055x | - | candidate_002 | 3 wins / 0 regressions, weighted +4.52% |

## Unseen test family

`mcflashinfer-append-paged-kv` (McFlashInfer `4d23f89fab846c48f40dc096a90fcb2b3ea3e006`, `include/flashinfer/page.cuh` + `csrc/page.cu`). No prior KDA workspace, package, ledger or run uses the family. The candidate is `flat_exact_grid`, a novel exact-grid work mapping against the pinned-source baseline port. Test-only; ran after `selection.json`.

Correctness: 9 workloads + 9 baseline-arm cases + 5 negatives + 3 invariants, all passing.

| Workload | Baseline ms | Candidate ms | Speedup | A/A (arm-median) |
|---|---|---|---|---|
| main | 0.03089 | 0.03132 | 0.986x | 0.164% |
| scattered | 0.03090 | 0.03118 | 0.991x | 0.426% |
| small | 0.00719 | 0.00578 | 1.245x | 0.746% |
| nhd | 0.03062 | 0.03118 | 0.982x | 0.155% |
| bf16 | 0.03095 | 0.03124 | 0.991x | 0.228% |

The test result is a held-out observation, not a promotion.

## Profiler diagnosis

mcTracer: `failed` (returncode 124, RPC timeout); mcProfiler: `manual_required` (not installed). The checked diagnosis cites measured mx-smi XCORE readings (1125 MHz boost before/after the warm benchmark) and the pre-registered experiment artifacts; `diagnosis_check.json` passes.

## Verification and controls

`verification.json` passed: True. It covers the freeze hash, package/task/evaluator hashes, split roles, the 34 paired items, all three campaign duels, the strict same-binary controls (mctlass and block-sparse pass; the two-module mcoplib is rejected by `--check-duel`), test-after-selection order, the exact test workload set, workspace checks, formal ledger entries (`agent_dirty=false`, frozen manifest hash) and the negative controls (freeze mismatch, split mismatch, test workload in validation, test without selection, duel pair mismatch, test-package duel pair).

## Wiki handoff

`wiki_candidates.jsonl`, `WIKI_ISSUES.md` and `query-regression.jsonl` are produced outside the Wiki; the issues are appended to the shared `round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.
