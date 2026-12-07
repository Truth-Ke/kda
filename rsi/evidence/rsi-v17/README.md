# RSI v17 evidence index

Campaign `rsi-v17-continuous`; frozen manifest `6dbb1344cd0c10af56f34d3d184824c34a59d6b727acdb78261c4c3becb09fc4`; split
`e59075cac0222d2cd23dbb337b39217fcd0c1fbaf018d2baa90a56b56a5131aa`; preflight `bb60ab43352529d218101a994f55087b98c2cf1a80a76074e4bfaad39b954472`; freeze
record `32c6c8e68d87576476a61e1d9da7dfa7bea303de0713578a66c90b6b22c02930`; campaign code
`d897f0f8f32e215307ca3c7709cee3a69f2cf524` (251 unit tests); Wiki commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`.
The live campaign is at `metax-eval/round-cont-opt/campaign-v17/`; the
workspaces are under `metax-tasks/v17/` (outside this repo).

The v17 KDA change is the pre-freeze campaign preflight: the development
correctness/benchmark artifacts of every bound package and the development
duel of every measured family are checked with the existing stage/duel
semantics, and `campaign.check_freeze` refuses a freeze that does not bind a
passing preflight record by path and sha256.

## Experiment loop

| Diagnosis | Experiment | Cause | Outcome |
|---|---|---|---|
| bs-largeregression-v17 | v17-causal-sweep | split geometry and per-element division dominate large at B=32 | `refuted` |
| bs-largeregression-v17 | v17-incumbent-confirmation | four-position vectorized mapping beats the incumbent without regressing | `supported` |

The confirmation drove the v17 challenger (`vec4`, `candidate_002` in the
v17 package; `candidate_003` in the family lineage).

## Measured families

**mctlass**

| run | candidate | main | guard_128 | guard_160 | guard_256 | guard_512 | guard_1024 | held_out_768 |
|---|---|---|---|---|---|---|---|---|
| run_001 | candidate_000 | 1.0011 | 1.0011 | 1.0005 | 1.0011 | 1.0006 | 1.0034 | 0.9928 |
| run_002 | candidate_001 | 1.7892 | 1.7303 | 1.4463 | 1.2546 | 1.1425 | 1.2865 | 1.2138 |
| run_003 | candidate_002 | 1.1416 | 1.7393 | 1.4699 | 1.4720 | 1.3690 | 1.3110 | 1.3234 |

**mcoplib**

| run | candidate | main | guard_e256_fp16 | guard_e320 | guard_e384 | guard_e448 |
|---|---|---|---|---|---|---|
| run_001 | candidate_000 | 1.0000 | 1.0049 | 1.0163 | 0.9989 | 0.9971 |
| run_002 | candidate_001 | 0.9979 | 0.9951 | 1.0007 | 0.9997 | 0.9836 |
| run_003 | candidate_002 | 1.1097 | 1.1170 | 1.0218 | 0.9978 | 0.9992 |

**bsparse**

| run | candidate | main | large | mixed | block24 | batch1 |
|---|---|---|---|---|---|---|
| run_001 | candidate_001 | 1.2051 | 0.6664 | 0.6971 | 0.7717 | 3.3853 |
| run_002 | candidate_002 | 2.0691 | 1.1398 | 1.5438 | 1.6541 | 8.0763 |

| Family | Duel | incumbent | candidate | wins | regressions | weighted delta | same binary |
|---|---|---|---|---|---|---|---|
| mctlass | run_004 | candidate_000 | candidate_001 | 4 | 1 | +18.80% | True |
| mcoplib | run_005 | candidate_000 | candidate_002 | 2 | 0 | +5.59% | False |
| bsparse | run_003 | candidate_001 | candidate_002 | 5 | 0 | +27.97% | True |

## Unseen test family

`tileops-min-p-mask` (TileOPs-Metax `916221870e092fff9c2219ef7d15f2e52299e141`).
The candidate is `candidate_001`; correctness passed
on 9 workloads,
5 baseline-arm cases,
7
negatives and 2
invariants. Test-only; ran after `selection.json`.

| Workload | Baseline ms | Candidate ms | Speedup | A/A (arm-median) |
|---|---|---|---|---|
| main | 0.247104 | 0.171808 | 1.4383 | 0.311% |
| bf16 | 0.072232 | 0.046030 | 1.5692 | 0.087% |
| small | 0.019137 | 0.036428 | 0.5253 | 0.166% |
| large_batch | 0.170192 | 0.194968 | 0.8729 | 0.084% |
| fp32 | 0.133040 | 0.075626 | 1.7592 | 0.067% |

The test result is a held-out observation, not a promotion.

## Profiler diagnosis

mcTracer and mcProfiler were not rerun for v17; the checked diagnosis
`bs-largeregression-v17` cites measured mx-smi in-bench XCORE readings
(1125 MHz boost before and after the confirmation bench) and the two
experiment summaries, and `diagnosis_check.json` passes. No NCU metric name,
invented roofline or hardware-counter claim is present.

## Verification and controls

`verification.json` passed: `True`. It covers the
freeze/preflight binding, package/task/evaluator hashes, split roles, the 34
paired items, the three campaign duels, the strict controls, test-after-
selection, the exact test workload set, workspace checks, formal ledger
entries and the preflight negative controls.

## Wiki handoff

`wiki_candidates.jsonl`, `WIKI_ISSUES.md` and `query-regression.jsonl` are
produced outside the Wiki; the issues are appended to the shared
`round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page, schema or index was edited.
