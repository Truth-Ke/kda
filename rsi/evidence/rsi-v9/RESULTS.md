# RSI v9 C500 and negative-check evidence

Evidence for the three v9 fixes: required per-arm burst minima, the
`device.visibility` binding to `--device`, and the fresh clock-handshake
markers. The positive run is a real C500 benchmark; the negative checks are
the same CLI on real archived documents.

## Positive C500 run (attempt 5)

- KDA: clean detached worktree at v9 commit `67018f3` (`agent_dirty: false`).
- Workspace/device: `metax-eval/rsi-v8-validation/vector-scale`, GPU 6,
  `0000:3b:00.0`, `CUDA_VISIBLE_DEVICES=6`, MACA 3.8.2.6, cucc 1.0.0.
- Command (same as the v8 validation, plus the v9 checker):

```bash
KDA=/tmp/kda-v9-clean python3 "$KDA/scripts/kda.py" run \
  --platform metax --stage benchmark --device 6 \
  --log-dir runs/run_001/benchmark_log \
  --expect-json runs/run_001/benchmark.json --check-benchmark \
  --window-floor-ms 2.0 \
  --evaluator-file scripts/benchmark.sh \
  --evaluator-file scripts/validate.sh \
  --evaluator-file src/vector_scale.cu \
  -- bash scripts/benchmark.sh run_001
```

Result: attempt 5, exit 0, `--check-benchmark` passed with
`expected_device: 6` and `window_floor_ms: 2.0`; burst 64; raw windows
6.2804/6.3654 ms; A/A 0.1364%; clocks 1125/1125; speedup 1.0136 (control).
The ledger line (`provenance_attempt5.jsonl`) records
`agent_commit 67018f3…ef46`, `agent_dirty false`, prompt/tool/evaluator
hashes, and the environment snapshot; no provenance errors. The full
five-attempt ledger is `benchmark_attempts_v9.jsonl`.

## v9.1 race-forced run (attempt 6) and normal run (attempt 7)

The first v9 stale check had a startup race: the stage script starts the
runner before the sampler, so a READY touched during Python startup looked
pre-existing. The updated validation script (`workspace/benchmark.sh`) now
removes the markers, records `FRESH_AFTER=$(date +%s.%N)`, starts the runner,
and passes `--fresh-after "$FRESH_AFTER"` to both clock commands. The
evidence-only `CLOCK_START_DELAY_S` forces the race when non-zero.

- Attempt 6 with `CLOCK_START_DELAY_S=2`: the runner reaches READY during the
  delay, before the sampler starts; exit 0, `--check-benchmark` passed,
  burst 64, raw windows 6.2684/6.3598 ms, A/A 0.1181%, clocks 1125/1125.
  The fresh READY was accepted by the cutoff, not by winning the startup
  race.
- Attempt 7 without the delay: exit 0, check passed, raw windows
  6.2743/6.3596 ms, A/A 0.2327%, clocks 1125/1125.
- Both ledger lines record `agent_commit 64343db…`, `agent_dirty false` and
  no provenance errors. The two lines are
  `benchmark_attempts_v91.jsonl`; the clock snapshots are
  `clock_before.json`/`clock_after.json`.

## Negative checks

All commands use the v9 CLI on the C500-validated document:

| Check | Result |
|---|---|
| minima removed | exit 5, two "required positive integer (per-arm calibration minimum)" problems (`check_nominima.json`) |
| visibility `CUDA_VISIBLE_DEVICES=5`, `--device 6` | exit 5, "does not match --device 6" (`check_device_mismatch.json`) |
| same document, `--device 5` | exit 0 (`check_device_match.json`) |
| same document, no `--device` | exit 0, binding skipped (`check_no_device.json`) |
| pre-existing READY | exit 3, "wait marker already exists (stale ready state)" (`clock_stale_ready.txt`) |
| pre-existing GO | exit 3, "release marker already exists (stale go state)" (`clock_stale_go.txt`) |

The stale-marker checks run before the backend is touched; no clock sample is
taken from a stale state.
