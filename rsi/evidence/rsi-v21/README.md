# RSI v21 evidence

Campaign `rsi-v21-continuous`: seven measured families (mctlass, mcoplib,
McFlashInfer block-sparse offsets, TileOPs min-p, flashattn layer norm,
vLLM-MetaX silu-and-mul, TileKernels-Metax batched transpose) and the
sixth-library unseen test (TileLang-Metax top-k).

The live campaign directory is
`metax-eval/round-cont-opt/campaign-v21/`; this directory is the repository
copy. `stage-log.jsonl` is the exact concatenation of the live ledgers.
`determinism/` holds every toolchain probe record and
`failed-attempts/` holds the first mctlass guard record (a non-positive
attempt, kept so the retry path is auditable).

## Determinism probe

Eleven records. Seven families were deterministic on the first pair;
mctlass was deterministic in its first three pairs:
`mctlass-dense-gemm-4.json` is the nondeterministic pair
`f8c1681d...` / `326904b2...` with retry
`{max_attempts: 16, identity_check: pre_post}`. The formal first build
produced `f8c1681d...`, its idle rebuild produced `326904b2...` and the
stage failed; the retried build used the nondeterministic record and
reproduced the frozen `326904b2...`/`5c68bfac...` lineage.

## Measured families

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | +37.82% | candidate |
| mcoplib | run_005 | 2 | 0 | +5.42% | candidate |
| block-sparse | run_003 | 5 | 0 | +28.88% | candidate |
| min-p | run_006 | 1 | 0 | +10.84% | candidate |
| flashattn | run_007 | 0 | 0 | -0.49% | incumbent |
| vLLM | run_008 | 0 | 0 | -0.18% | incumbent |
| TileKernels transpose | run_009 | 5 | 0 | +5.35% | candidate |

## Sixth-library unseen test

TileLang-Metax top-k, candidate `tournament` against the library serial
reduce-max port: correctness passes; formal speedups are main 3.4524, large
4.0807, wide 22.6166, tall 0.7563, batch_large 0.2396, with every A/A below
0.23%. It is an observed transfer result, not a promotion. See
`summary.json` for the per-workload rows and `../rsi-v21.md` for the
interpretation.

## Caveats

- Per-stage agent tokens are not instrumented; `token-usage.json` records the
  stage attempts.
- mcTracer and mcProfiler were not rerun; no profiler or hardware-counter
  claim is made.
- The freeze-check ledger was rebuilt from the 53 persisted per-stage check
  files after the resume reset the append-only log; retries share a stage
  label and the last check per label is retained.
