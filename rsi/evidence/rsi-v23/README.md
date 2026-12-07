# RSI v23 evidence

Campaign `rsi-v23-continuous`: the eight v22 measured families as the regression and the eighth-library unseen test (gpuBenchmark cross product).

The live campaign directory is `metax-eval/round-cont-opt/campaign-v23/`; this directory is the repository copy.
`freeze-checks.jsonl` has 89 append-only entries and `freeze-checks/` has 89 unique per-attempt files; a retry reuses a label but never overwrites its predecessor. `determinism/` holds every sampling-policy probe record.

## Determinism sampling

- `flashattn-layer-norm.json`: state deterministic, 4/4 pairs, confidence sampled.
- `gpubenchmark-cross.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mcflashinfer-block-sparse-offsets.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mcoplib-moe-gate.json`: state deterministic, 4/4 pairs, confidence sampled.
- `mctlass-dense-gemm.json`: state nondeterministic, 2/8 pairs, confidence conflict.
- `tilekernels-batched-transpose.json`: state deterministic, 4/4 pairs, confidence sampled.
- `tilelang-topk.json`: state deterministic, 4/4 pairs, confidence sampled.
- `tileops-min-p-mask.json`: state deterministic, 4/4 pairs, confidence sampled.
- `vllm-silu-and-mul.json`: state deterministic, 4/4 pairs, confidence sampled.

Policy: up to `pairs` clean build pairs, every pair recorded; a `deterministic` claim needs at least `min_pairs` equal pairs; a single conflicting pair escalates to `nondeterministic` with the declared `{max_attempts, identity_check: pre_post}` retry policy, and the build guard's idle replay plus pre/post identity check remain the backstop.

## Resume-safe evidence

The freeze-check ledger has 89 append-only entries and `freeze-checks/` has 89 unique per-attempt files. Each entry stores `seq`, `check_id`, `previous_sha256`, the per-attempt `output` and `output_sha256`; KDA opens the ledger in append mode only. Labels with more than one attempt: `mctlass-dense-gemm-run_001-benchmark` x2, `mctlass-dense-gemm-run_001-build` x3, `mctlass-dense-gemm-run_001-validate` x2, `mctlass-dense-gemm-run_002-build` x25.

The v21 resume incident is why the ledger is append-only: v21 truncated the freeze-check log at every invocation, including `--resume`, and rebuilt it from the last per-stage file per label. v22 introduced one unique per-attempt record and one chained ledger line per invocation; v23 keeps that contract with a fresh ledger, never truncates on resume, and `campaign-evidence` rejects a reset, rebuilt, missing, duplicated or unledgered record.

## Wiki state

The queries ran against `/mnt2/kezengxiang/inference/kerenl/MetaX-KernelWiki` at commit `639db7fd4daf4272faee66173cb46191e4f65137` with 81 uncommitted paths (`wiki-state.json`); the Wiki working tree was read-only for the campaign.

## Measured families

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | +30.85% | candidate |
| mcoplib | run_005 | 2 | 0 | +5.45% | candidate |
| bsparse | run_003 | 5 | 0 | +27.85% | candidate |
| minp | run_006 | 1 | 0 | +14.48% | candidate |
| flashattn | run_007 | 0 | 0 | -0.53% | incumbent |
| vllm | run_008 | 0 | 0 | -0.48% | incumbent |
| transpose | run_009 | 5 | 0 | +5.18% | candidate |
| tilelang | run_010 | 3 | 0 | +45.29% | candidate |

## Eighth-library unseen test

gpuBenchmark cross product, candidate `candidate_001` (vec2) against the library one-row-per-thread cross3 mapping: correctness pass True, 10 workloads, 5 negatives, 4 invariants. Formal speedups: main 0.901, large 0.844, wide 0.864, tall 0.889, odd 0.898.

## Caveats

- Per-stage agent tokens are not instrumented; `token-usage.json` records the stage attempts.
- mcTracer and mcProfiler were not rerun; no profiler or hardware-counter claim is made.
- The freeze-check ledger is append-only per attempt; a retry shares a stage label but never overwrites its predecessor.
- The first formal invocation collided with the mcoplib determinism probe and the build guard refused the mctlass build; the aborted attempt is preserved under `failed-attempts/` and is not counted as a campaign stage.
- The v22 task workspaces are deleted only after the v23 formal builds reproduce their frozen lineage and the evidence is committed; the campaign preflight record is the snapshot taken when they existed.

- A first clean-checkout attempt (preserved outside this directory under
  `metax-eval/round-cont-opt/failed-attempts-v23/dirty-checkout-run/`) was
  rejected because `docs/rsi-v23.md` was edited after its freeze; every
  formal stage recorded `agent_dirty: true`. It is not evidence. The clean
  re-run has its own manifest, preflight and freeze, and the mctlass
  `run_002` binary needed 25 build attempts in the accepted run.
- The v22 task workspaces remain under `metax-tasks/v22/`: the cleanup was
  blocked by the environment's permission system as irreversible local
  destruction. The v23 evidence does not depend on them; the preflight record
  is the snapshot taken when they existed.
