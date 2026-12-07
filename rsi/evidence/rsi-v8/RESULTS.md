# RSI v8 C500 validation — results

A focused C500 experiment for the KDA v7 device/clock inputs and the v8
attempt and frozen-floor gates. This is a harness experiment, not an operator
submission: the measured workload is real device work, but the point is that
the evidence gates fire and the failed attempt survives.

## Workspace and environment

- KDA: branch `rsi/v8`, commits `8f9c6e2` (v8.1/v8.2) and `c56d836` (v8.3
  provenance).
- Workspace: `/mnt2/kezengxiang/inference/kerenl/metax-eval/rsi-v8-validation/vector-scale`
  (outside the KDA repository; the `workspace/` directory here is a copy of
  the contract, source and stage scripts).
- Device: GPU 6, physical `0000:3b:00.0`, `CUDA_VISIBLE_DEVICES=6`
  (`MACA_VISIBLE_DEVICES=6`), pinned by `kda.py --device 6`.
- Environment: C500, MACA `3.8.2.6`, cucc `1.0.0`, 8 devices.
- Operator: `out[i] = 1.25 * in[i]`, `N = 16,777,216` fp32 (64 MiB per
  buffer); scalar SIMT baseline and float4 candidate in one binary.

## Commands

Probe:

```bash
python3 "$KDA/scripts/kda.py" probe --platform metax --device 6 \
  --output runs/run_000/environment.json
```

Build / validate / benchmark are the `task.yaml` commands. The benchmark was
run four times in the same log directory to exercise attempts (the fourth is
the v8.3 provenance run below):

```bash
# attempt 1: the stage script lost its KDA path; the runner timed out
BURST=2  python3 "$KDA/scripts/kda.py" run ... --stage benchmark ...
# attempt 2: 0.2 ms windows, below the frozen 2.0 ms floor
BURST=2  python3 "$KDA/scripts/kda.py" run ... --stage benchmark ...
# attempt 3: 6.3 ms windows
BURST=64 python3 "$KDA/scripts/kda.py" run ... --stage benchmark ...
```

The build also needed three attempts (two C++ compile errors in the
experiment runner, then success). Those are real retries the ledger captured.

## Results

### Build (3 attempts)

| attempt | exit | declared manifest | archived |
|---|---|---|---|
| 1 | 1 | missing | `attempts/attempt_001/` (stderr has the lambda error) |
| 2 | 1 | missing | `attempts/attempt_002/` (stderr has the `arg_value` error) |
| 3 | 0 | valid | latest attempt at the build root |

Manifest: source `ea28321f…95a9`, binary `f411959d…60e8`, build command,
cucc `1.0.0`, MACA `3.8.2.6`, `CUDA_VISIBLE_DEVICES=6`, `0000:3b:00.0`.
The first two attempts' stderr survived even though the build stage rewrote
the run-root logs.

### Validate

Exit 0. `correctness.json` pass: `max_abs=0`, `max_rel=0`, `rmse=0`,
`cosine=1`, `normalized_margin=0`, non-finite 0; the `wrong_scale` negative
was rejected (`max_abs=4.98`, margin 498047); inputs unchanged and repeat
calls bit-equal. The source/binary hashes match the build.

### Benchmark attempts

| attempt | burst | raw windows (candidate / baseline) | A/A | clocks | wrapper |
|---|---|---|---|---|---|
| 1 | 2 | — (script error before timing) | — | — | exit 1, no declared JSON |
| 2 | 2 | 0.2030 / 0.2058 ms | 0.7403% | 1125 / 1125 boost | **exit 5**: 3 problems |
| 3 | 64 | 6.2625 / 6.3493 ms | 0.0946% | 1125 / 1125 boost | exit 0, check passed |

Attempt 2's wrapper problems (verbatim in
`evidence/evidence_check_fail_attempt2.json`):

```text
workload[main].burst: 2 is below max(per-arm minima) 20
workload[main].window_ms: window 0.2030 ms is below the 2.0 ms floor
workload[main].baseline_window_ms: window 0.2058 ms is below the 2.0 ms floor
```

Attempt 2's declared `benchmark.json` is preserved at
`evidence/benchmark_fail_attempt2.json`; attempt 3's passing document is
`evidence/benchmark_valid.json`. Both `benchmark_log/attempts.jsonl` records
are in `evidence/benchmark_attempts.jsonl`; the failed entry carries the
three problems above, the passing entry carries none.

The frozen-floor requirement was also checked on the passing document with
the two raw arrays removed:

- `--window-floor-ms 2.0` -> exit 5 with "`window_ms`: required to check the
  2 ms frozen floor" and the same for `baseline_window_ms`.
- default 0.2 ms floor -> exit 0 (the schema floor keeps raw windows
  optional).

### Clock handshake

Both `kda.py clock --device 6 --wait-for …/clock_before.ready --release
…/clock_before.go` and the `clock_after` call returned boost readings while
the runner kept the measured workload running: selected device GPU#6,
`0000:3b:00.0`, visibility `CUDA_VISIBLE_DEVICES=6`, XCORE 1125 MHz before
and after. The two JSON snapshots are `evidence/clock_before.json` and
`evidence/clock_after.json`.

## v8.3 provenance run (attempt 4)

The valid benchmark was re-run through a clean detached worktree at the v8.3
commit `c56d8369ccde799b29a1edc2f93894cc6c4ae747`, so the recorded checkout
is clean (`agent_dirty: false`). The task declared its reference/timer files:

```bash
KDA=/tmp/kda-v83-clean python3 "$KDA/scripts/kda.py" run \
  --platform metax --stage benchmark --device 6 \
  --log-dir runs/run_001/benchmark_log \
  --expect-json runs/run_001/benchmark.json --check-benchmark \
  --window-floor-ms 2.0 \
  --evaluator-file scripts/benchmark.sh \
  --evaluator-file scripts/validate.sh \
  --evaluator-file src/vector_scale.cu \
  -- bash scripts/benchmark.sh run_001
```

Result: attempt 4, exit 0, `--check-benchmark` passed; burst 64; raw windows
6.2725/6.3603 ms; A/A 0.1565%; clocks 1125/1125; speedup 1.0135 (still a
control, no performance claim). The ledger line
(`evidence/provenance_attempt.jsonl`) records:

- `agent_commit c56d8369…e747`, `agent_dirty false`
- `prompt_sha256 5fb47da7…95be`, `tool_sha256 0b4744e4…c257`,
  `evaluator_sha256 e6c8f1ba…e835`
- `evaluator_files`: `scripts/benchmark_evidence.py`, `scripts/kda.py`,
  `scripts/benchmark.sh`, `scripts/validate.sh`, `src/vector_scale.cu`
- `environment_sha256 71e1af4b…31fb`; chip C500, 8 devices, MACA 3.8.2.6,
  cucc 1.0.0, KMD 2.15.9, torch 2.10.0+metax3.8.2.2, GPU 6
  `0000:3b:00.0`, `CUDA_VISIBLE_DEVICES=6`
- no provenance errors.

The complete four-attempt ledger is
`evidence/benchmark_attempts_v83.jsonl`; the passing check is
`evidence/evidence_check_attempt4.json`. The v8.3 ledger line is 2,106 bytes;
the three v8.1/v8.2 lines total 2,674 bytes (about 890 bytes each), so the
provenance block costs roughly 1.2 KB per attempt, negligible beside the
declared benchmark document copy (round 9's was 539 KB).

## Interpretation

- The v7 `--device` pin and the warm-state handshake work on this host: both
  samples are in the boost class and resolve to the physical device.
- v8.2's frozen floor is not bypassable by omitting the raw windows: the
  same check that accepts a 6.3 ms document rejects a 0.2 ms one, and the
  missing-window document fails with a precise instruction.
- v8.1 preserves the failed attempt: the short-window benchmark document,
  its `evidence_check.json` and its stdout/stderr are under
  `attempts/attempt_002/`, and the ledger records the three problems. This is
  what round 9 did by hand (`benchmark_fail1/2`), now done by the wrapper.

## Limits

- One GPU, one run. The candidate is a control (`speedup 1.013x`, A/A
  0.095%); no performance claim is made.
- The runner derives the calibrated minima from the timed per-call medians
  (a harness simplification) and intentionally allowed attempt 2 to run with
  a burst below them so the gate could be observed. A real task must
  calibrate before timing.
- The clock samples are two external snapshots per attempt, not a continuous
  clock trace.
