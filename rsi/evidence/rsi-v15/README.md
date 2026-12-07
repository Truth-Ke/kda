# RSI v15 evidence index

Campaign `rsi-v15-generalization`; frozen manifest `d8fd804b25d4977c1a6f50256c60870672bb7575ebde50beee0105236b75070d`; freeze record `8c7aafd866ce287b9c8740eb000cd59e56b2e0de46578578c6baae6983cc924f`; split `6ef34e802bbceb36b60419763b4a017374f3dab2ad475ba7d03629d93a789c90`; campaign code `4efaeb9380ec9dc574dc646fa20cf57f4fca1c7a`; post-campaign `9041ed4` (profile-summary check path) is unit-tested but not part of the C500 campaign; 221 unit tests; Wiki commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`.
The live campaign is at `metax-eval/round-cont-opt/campaign-v15/`; the workspaces are under `metax-tasks/v15/` (outside the KDA repository).

## Measured families (regression under the v15 KDA)

| Family | run_001 | run_002 | run_003 | Selection | Campaign duel |
|---|---|---|---|---|---|
| mctlass | 0.9997x | candidate_001 1.7982x | candidate_002 1.0172x | candidate_001 | 6 wins / 0 regressions, weighted +37.85% |
| mcoplib | 1.0000x | candidate_001 0.9980x | candidate_002 1.1097x | candidate_002 | 2 wins / 0 regressions, weighted +5.64% |

## Unseen test family

`mcflashinfer-block-sparse-offsets` (McFlashInfer `4d23f89fab846c48f40dc096a90fcb2b3ea3e006`, `include/flashinfer/page.cuh` + `csrc/page.cu`). It has no prior KDA workspace, package, ledger or run, and no Wiki template; it is test-only and absent from selection and the duels. The candidate is a novel `split_position_chunks` implementation against the pinned-source baseline port. The benchmark is the KDA ABBA protocol with a frozen 2.0 ms floor and 3.0% A/A threshold.

| Workload | Baseline ms | Candidate ms | Speedup | A/A (arm-median) |
|---|---|---|---|---|
| main | 0.01480 | 0.00939 | 1.576x | 0.217% |
| large | 0.00817 | 0.00922 | 0.886x | 1.207% |
| mixed | 0.00956 | 0.00928 | 1.031x | 0.445% |
| block24 | 0.00820 | 0.00762 | 1.077x | 0.193% |
| batch1 | 0.04520 | 0.01475 | 3.065x | 0.593% |

The test result is a held-out observation, not a promotion: the candidate helps the small-batch cases (B=8 and B=1) and regresses the B=32 case once the baseline already fills the device. The correctness matrix has 9 workloads (5 benchmark + 4 edge), 9 baseline-arm cases, 5 negatives and 3 invariants, all passing.

## Profiler diagnosis (real C500)

mcTracer: `failed` with `returncode=124` (RPC endpoint timeout); mcProfiler: `manual_required` (not installed). The checked diagnosis uses measured mx-smi XCORE readings (1125 MHz, boost, before and after the warm benchmark) as `observed`, keeps the occupancy hypothesis unverified and names three distinguishing experiments. `diagnosis_check.json` passes.

## Verification and controls

`verification.json` passed: True. It covers the freeze hash, package/task/evaluator hashes, split roles, 24 paired items, both campaign duels, the strict same-binary control (mctlass exit 0, two-module mcoplib exit 5), the test-after-selection order, exact test workload set, workspace checks, formal ledger entries (`agent_dirty=false`, frozen manifest hash) and the negative controls (freeze mismatch, split mismatch, test workload in validation, test without selection, duel pair mismatch, test-package duel pair).

## Wiki handoff

`wiki_candidates.jsonl`, `WIKI_ISSUES.md` and `query-regression.jsonl` are produced outside the Wiki; the issues are appended to the shared `round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.
