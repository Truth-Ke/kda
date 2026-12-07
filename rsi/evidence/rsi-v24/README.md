# RSI v24 evidence

Campaign `rsi-v24-continuous`: the eight v23 measured families as the regression and the ninth-library unseen test (maca-samples vector add).

The live campaign directory is `metax-eval/round-cont-opt/campaign-v24/`; this directory is the repository copy.
`freeze-checks.jsonl` has 61 append-only entries and `freeze-checks/` has 61 unique per-attempt files; a retry reuses a label but never overwrites its predecessor. `determinism/` holds every sampling-policy probe record.

## Determinism sampling

- `flashattn-layer-norm.json`: state deterministic, 4/4 pairs, confidence sampled.
- `maca-samples-vector-add.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mcflashinfer-block-sparse-offsets.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mcoplib-moe-gate.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mctlass-dense-gemm.json`: state nondeterministic, 2/8 pairs, confidence conflict.
- `tilekernels-batched-transpose.json`: state deterministic, 4/4 pairs, confidence sampled.
- `tilelang-topk.json`: state deterministic, 4/4 pairs, confidence sampled.
- `tileops-min-p-mask.json`: state deterministic, 4/4 pairs, confidence sampled.
- `vllm-silu-and-mul.json`: state deterministic, 4/4 pairs, confidence sampled.

Policy: up to `pairs` clean build pairs, every pair recorded; a `deterministic` claim needs at least `min_pairs` equal pairs; a single conflicting pair escalates to `nondeterministic` with the declared `{max_attempts, identity_check: pre_post}` retry policy, and the build guard's idle replay plus pre/post identity check remain the backstop.

## Resume-safe evidence

The freeze-check ledger has 61 append-only entries and `freeze-checks/` has 61 unique per-attempt files. Each entry stores `seq`, `check_id`, `previous_sha256`, the per-attempt `output` and `output_sha256`; KDA opens the ledger in append mode only. Labels with more than one attempt: `mctlass-dense-gemm-run_001-build` x2.

The v21 resume incident is why the ledger is append-only: v21 truncated the freeze-check log at every invocation, including `--resume`, and rebuilt it from the last per-stage file per label. v22 introduced one unique per-attempt record and one chained ledger line per invocation; v24 keeps that contract with a fresh ledger, never truncates on resume, and `campaign-evidence` rejects a reset, rebuilt, missing, duplicated or unledgered record.

## Wiki state

The queries ran against `/mnt2/kezengxiang/inference/kerenl/MetaX-KernelWiki` at commit `639db7fd4daf4272faee66173cb46191e4f65137` with 81 uncommitted paths (`wiki-state.json`); the Wiki working tree was read-only for the campaign.

## Measured families

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | +30.90% | candidate |
| mcoplib | run_005 | 2 | 0 | +5.55% | candidate |
| bsparse | run_003 | 5 | 0 | +27.97% | candidate |
| minp | run_006 | 1 | 0 | +14.70% | candidate |
| flashattn | run_007 | 0 | 0 | -0.48% | incumbent |
| vllm | run_008 | 0 | 0 | -0.37% | incumbent |
| transpose | run_009 | 5 | 0 | +5.31% | candidate |
| tilelang | run_010 | 3 | 0 | +45.34% | candidate |

## Ninth-library unseen test

maca-samples vector add, candidate `candidate_001` (vec4) against the sample one-element-per-thread add mapping: correctness pass True, 10 workloads, 5 negatives, 4 invariants. Formal speedups: main 1.218, large 1.502, wide 1.375, tall 1.066, odd 1.224.

## Caveats

- Per-stage agent tokens are not instrumented; `token-usage.json` records the stage attempts.
- mcTracer and mcProfiler were not rerun; no profiler or hardware-counter claim is made.
- The freeze-check ledger is append-only per attempt; a retry shares a stage label but never overwrites its predecessor.
- The v23 task workspaces remain under `metax-tasks/v23/`: the cleanup was blocked by the environment's permission system as irreversible local destruction. The v24 evidence does not depend on them; the preflight record is the snapshot taken when they existed.
- The formal test carries the transfer diagnosis in `test-decision.json`; `campaign-evidence` re-reads its raw benchmark and retrieved Wiki pages.

