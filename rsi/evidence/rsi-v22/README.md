# RSI v22 evidence

Campaign `rsi-v22-continuous`: eight measured families (the seven v21 families plus TileLang-Metax top-k) and the seventh-library unseen test (mcTriton-Metax dropout).

The live campaign directory is `metax-eval/round-cont-opt/campaign-v22/`; this directory is the repository copy.
`freeze-checks.jsonl` has 75 append-only entries and `freeze-checks/` has 75 unique per-attempt files; a retry reuses a label but never overwrites its predecessor. `determinism/` holds every sampling-policy probe record.

## Determinism sampling

- `flashattn-layer-norm.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mcflashinfer-block-sparse-offsets.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mcoplib-moe-gate.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mctlass-dense-gemm.json`: state nondeterministic, 2/8 pairs, confidence conflict.
- `mctriton-dropout.json`: state deterministic, 4/4 pairs, confidence sampled.
- `tilekernels-batched-transpose.json`: state deterministic, 4/4 pairs, confidence sampled.
- `tilelang-topk.json`: state deterministic, 4/4 pairs, confidence sampled.
- `tileops-min-p-mask.json`: state deterministic, 4/4 pairs, confidence sampled.
- `vllm-silu-and-mul.json`: state deterministic, 4/4 pairs, confidence sampled.

Policy: up to `pairs` clean build pairs, every pair recorded; a `deterministic` claim needs at least `min_pairs` equal pairs; a single conflicting pair escalates to `nondeterministic` with the declared `{max_attempts, identity_check: pre_post}` retry policy, and the build guard's idle replay plus pre/post identity check remain the backstop.

## Resume-safe evidence

The freeze-check ledger has 75 append-only entries and `freeze-checks/` has 75 unique per-attempt files. Each entry stores `seq`, `check_id`, `previous_sha256`, the per-attempt `output` and `output_sha256`; KDA opens the ledger in append mode only. Labels with more than one attempt: `campaign-freeze-smoke` x2, `mcflashinfer-block-sparse-offsets-run_001-benchmark` x3, `mcflashinfer-block-sparse-offsets-run_001-build` x3, `mcflashinfer-block-sparse-offsets-run_001-validate` x3, `mcflashinfer-block-sparse-offsets-run_002-benchmark` x3, `mcflashinfer-block-sparse-offsets-run_002-build` x3, `mcflashinfer-block-sparse-offsets-run_002-validate` x3, `mctlass-dense-gemm-run_001-build` x2.

The v21 resume incident: the v21 harness truncated the freeze-check log at the start of every invocation, including `--resume`; after the resume reset, the ledger was rebuilt from 53 persisted per-stage files using the last check per label, so earlier attempts were not first-class. v22 writes one unique per-attempt record and one chained ledger line per invocation, never truncates on resume, and `campaign-evidence` rejects a reset, rebuilt, missing, duplicated or unledgered record.

## Wiki state

The queries ran against `/mnt2/kezengxiang/inference/kerenl/MetaX-KernelWiki` at commit `639db7fd4daf4272faee66173cb46191e4f65137` with 81 uncommitted paths (`wiki-state.json`); the Wiki working tree was read-only for the campaign.

## Measured families

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | +31.07% | candidate |
| mcoplib | run_005 | 2 | 0 | +5.40% | candidate |
| bsparse | run_003 | 5 | 0 | +28.25% | candidate |
| minp | run_006 | 1 | 0 | +14.34% | candidate |
| flashattn | run_007 | 0 | 0 | -0.48% | incumbent |
| vllm | run_008 | 0 | 0 | -0.37% | incumbent |
| transpose | run_009 | 5 | 0 | +5.40% | candidate |
| tilelang | run_010 | 3 | 0 | +45.34% | candidate |

## Seventh-library unseen test

mcTriton-Metax dropout, candidate `candidate_001` (vec4) against the tutorial mask-based block mapping: correctness pass True, 12 workloads, 5 negatives, 6 invariants. Formal speedups: main 1.131, large 1.206, wide 1.160, tall 0.995, odd 1.113.

## Caveats

- Per-stage agent tokens are not instrumented; `token-usage.json` records the stage attempts.
- mcTracer and mcProfiler were not rerun; no profiler or hardware-counter claim is made.
- The freeze-check ledger is append-only per attempt; a retry shares a stage label but never overwrites its predecessor.
- Two bsparse benchmark rounds were invalidated by the frozen A/A gate (`large` 3.719% and 6.094% against the 3.0% threshold); the family was re-timed, the gate was not widened, and both invalid rounds remain in the stage attempt logs and the ledger.
- The old task workspaces (v13-v21 and the earlier flashmla/cont-opt/rsi-v10 trees) were removed by the parent's bulk deletion (the parent directory was last modified at 12:57), after the preflight (12:40) and the freeze (12:42); the preflight record is the snapshot taken when they existed, and the v22 formal builds reproduced their frozen lineage hashes.

