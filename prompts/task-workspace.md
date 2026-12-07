# KDA MetaX Task Workspace Contract

This is the canonical operator contract. It owns the task fields frozen before
implementation, the evidence schemas the KDA stages bind, the stage commands,
the freeze rules and the stop conditions. Two companions do not replace it:

- `platforms/docs/metax-platform.md` carries validated MACA/C500 platform facts (build
  line, device visibility, event floor, clock behaviour). Read it before
  writing the build script.
- `prompts/checklists/` carries five short operational checklists (task
  modeling, retrieval, diagnosis, benchmark, recovery). They summarize this
  contract; if they disagree, this file wins.

Copy this file into an external task workspace; do not put task data in the
KDA repository. Use `run_dev*` for every non-formal run (probes, calibration,
spikes, retries): only that prefix is exempt from the provenance and
predecessor guards. Formal runs may use any unique `run_*` id; `run_000` and
`run_001` are examples, not a required numbering. Keep one workspace per
operator.

## Read first

Read `/mnt2/kezengxiang/inference/kerenl/kda/platforms/docs/metax-platform.md` before
writing the build script. Work only inside this workspace. Do not read the
parent repository, its git history, pre-RSI archives or evaluation tooling.
The only external inputs are KDA and the Wiki paths in this contract. Implement
from `task.yaml` and the Wiki, not from previous task code.

## Workspace tree

```text
<operator>/
├── task.yaml
├── AGENT_TASK.md          # this contract plus the task-specific brief
├── docs/draft.md
├── docs/plan.md
├── src/
├── scripts/
│   ├── build.sh
│   ├── validate.sh
│   ├── benchmark.sh
│   ├── diagnose.sh
│   ├── kda_guard.sh        # formal-run provenance check (below)
│   └── <language helpers>
├── runs/<run_id>/
│   ├── candidate.txt      # candidate_id and kernel variant for this run
│   ├── build/             # KDA log + source/binary hashes + manifest
│   │   ├── runner         # the measured binary (declared with --artifact)
│   │   ├── attempts/      # earlier attempts (command, logs, declared copies)
│   │   └── attempts.jsonl # one summary line per attempt
│   ├── validate/          # KDA log (same attempts layout)
│   ├── benchmark_log/     # KDA log (same attempts layout; benchmark.json is the evidence)
│   ├── environment.json   # probe snapshot (copied or re-probed per run)
│   ├── correctness.json
│   └── benchmark.json
├── candidates.jsonl
└── benchmark.csv
```

Every KDA stage log directory keeps the latest attempt at its root and
preserves earlier attempts under `attempts/attempt_NNN/`, with declared JSONs
copied under `attempts/attempt_NNN/declared/`; `attempts.jsonl` has one line
per attempt (exit code, duration, declared hashes, benchmark-check problems).
A retry therefore does not destroy the failed attempt; do not copy failure logs
by hand. Declare failing evidence with `--expect-json` so it is snapshotted
before the next attempt overwrites the run-root file. The latest attempt
remains the predecessor-evidence source for the next stage.

The four stage scripts are the only stable interface. They may call any
language or build system inside the workspace. `runs/<run_id>/candidate.txt`
is written before the build stage and contains
`<candidate_id> <kernel-variant>`; it is the run-scoped candidate identity. Do
not use a shared mutable file such as `scripts/active_candidate` to select a
candidate across runs.

Write the measured binary to `runs/<run_id>/build/runner` and time that copy.
A workspace-level `build/` directory is allowed for development, but it is not
the measured artifact: the next build overwrites it.

## task.yaml

Fill every field. Use `<fill>` until the field is known; a remaining `<fill>`
in `docs/plan.md` blocks timing.

```yaml
task:
  name: <operator>-<scope>
  objective: <user-facing goal>
  # optional: run_id_convention: "<how you name formal runs>"

target:
  platform: metax
  chip: C500
  device_visibility: "CUDA_VISIBLE_DEVICES=<n>"   # or MACA_VISIBLE_DEVICES=<n>
  sdk_version: detect
  compiler_version: detect

kernel:
  operator: <name>
  language: cuda_cpp | library_cpp | triton | tilelang
  dtype: <bf16|fp16|fp32|fp8|...>   # must match io inputs; use fp32 for FP32 logits
  layouts: [<layout>, ...]
  workloads:
    - {name: main, <shape fields>: <values>}
    - {name: guard_<name>, <shape fields>: <values>}

io:
  inputs: <shapes, dtypes, layouts, strides, alignment, alias rules>
  outputs: <shapes, dtypes, layouts>
  constraints: <divisibility, ranges, in-place rules>

semantics:
  <formula or contract clauses; the reference must implement the same clauses>

baseline:
  class: simt-reference | library-baseline | tuned-library
  source: <path or description>
  command: <exact command>
  notes: "A weak baseline is allowed only when labeled; do not call it a tuned-library comparison."

correctness:
  reference: "independent implementation; do not share conversion helpers with the device path"
  comparison: "full output; abs/rel, RMSE, cosine, normalized margin, non-finite count"
  tolerance_basis: "<dtype, accumulation, expected error distribution; freeze before timing>"
  tolerances: {atol: <value>, rtol: <value>}   # per-output keys allowed, e.g. q_atol/q_rtol/k_*
  negatives:
    - "<negative case sized to exceed the tolerance at the main workload scale>"
  invariants:
    - "inputs unchanged after the call"
    - "repeat calls bit-equal on the main workload"

benchmark:
  method: "device-side or fully synchronized; warm up with the measured workload; sample the XCORE clock after warm-up and before the first timed window, and again while warm after the last; ABBA windows; A/A noise; one burst per workload shared by both arms"
  unit: ms
  windows: ">= 6 ABBA groups; each window >= 200 us, and >= 2 ms for launch-bound workloads that must hold a 3% gate"
  aa_noise: "declared per workload in docs/plan.md before the baseline; aa_threshold_pct is that number and stays identical across runs; a measured A/A above it invalidates the run, it never widens the gate"
  comparison: "same source/build/binary/environment/workload; label baseline_class; baseline and candidate kernels in one binary, timed in one process; cross-run candidates require an in-process incumbent duel"

kda_path: /mnt2/kezengxiang/inference/kerenl/kda
commands:
  build: >-
    python3 "$KDA/scripts/kda.py" run --platform metax --stage build
    --device "$DEVICE"
    --log-dir runs/$RUN_ID/build --timeout 1800
    --expect-json runs/$RUN_ID/build/manifest.json
    --artifact runs/$RUN_ID/build/source.sha256
    --artifact runs/$RUN_ID/build/binary.sha256
    --artifact runs/$RUN_ID/build/runner
    -- bash scripts/build.sh $RUN_ID
  validate: >-
    python3 "$KDA/scripts/kda.py" run --platform metax --stage validate
    --device "$DEVICE"
    --log-dir runs/$RUN_ID/validate --timeout 1800
    --expect-json runs/$RUN_ID/correctness.json
    -- bash scripts/validate.sh $RUN_ID
  benchmark: >-
    python3 "$KDA/scripts/kda.py" run --platform metax --stage benchmark
    --device "$DEVICE"
    --log-dir runs/$RUN_ID/benchmark_log --timeout 1800
    --expect-json runs/$RUN_ID/benchmark.json --check-benchmark
    --window-floor-ms <frozen floor>
    -- bash scripts/benchmark.sh $RUN_ID
  diagnose: "bash scripts/diagnose.sh"

evidence:
  environment: runs/<probe_run>/environment.json   # shared probe snapshot; copy to runs/$RUN_ID/environment.json only if the run environment differs
  candidate: runs/$RUN_ID/candidate.txt
  build_hashes: runs/$RUN_ID/build/{source.sha256,binary.sha256,manifest.json,runner}
  stage_logs: runs/$RUN_ID/{build,validate,benchmark_log}/
  stage_attempts: runs/$RUN_ID/{build,validate,benchmark_log}/attempts.jsonl
  correctness: runs/$RUN_ID/correctness.json
  benchmark: runs/$RUN_ID/benchmark.json
  candidates: candidates.jsonl
  benchmark_csv: benchmark.csv

acceptance:
  correctness: required
  benchmark: required
  performance_target: <metric and threshold, or "improve above A/A noise">
  regression_policy: <guard thresholds and reject rule>

stop_conditions:
  time_budget_min: <e.g. 90>
  blocker_min: <e.g. 15>
  on_blocker: "record in STATUS.md, keep the best evidence, stop; do not fabricate"
```

Set `KDA` to the `kda_path` value, `DEVICE` to the `task.yaml` device, and
`RUN_ID` to the current run before running the commands; replace
`<frozen floor>` with the plan's window floor in milliseconds (>=0.2, for
example `2.0`); the benchmark JSON must then record `window_ms` and
`baseline_window_ms` for both arms. Run every stage from the workspace root:
relative `--expect-json`/`--artifact`/`--log-dir` paths resolve against the
process cwd. The `commands` block is shell text, not an argv array: `$KDA`,
`$DEVICE` and `$RUN_ID` are expanded by the caller's shell before `kda.py run`
executes the command without a shell. `--device` sets
`CUDA_VISIBLE_DEVICES` and `MACA_VISIBLE_DEVICES` for the stage and records
`KDA_DEVICE`; do not rely on the ambient environment. A bare
`bash scripts/...` run is development, not recorded stage evidence. A formal
run (any unique `run_*` id outside `run_dev*`) must be produced only through
these commands; the scripts enforce it with the provenance check below.
Development runs may use `run_dev*` and are exempt. `--timeout 1800` is a
backstop; the task's own scripts should still bound their subprocesses. Probe
with `kda.py probe --platform metax --device "$DEVICE" --output
runs/<probe_run>/environment.json`; a missing, stale or malformed declared JSON
fails a stage with exit 5, because a declared JSON must be written during that
stage, not reused. The stage command's own exit code still wins.
`--expect-json` is repeatable; declare each promised JSON
(for example a duel result) instead of hiding it in an undeclared file. Do not
time a candidate before `correctness.json` passes.

### Formal-run provenance

`kda.py run` sets `KDA_STAGE`, `KDA_LOG_DIR`, `KDA_PLATFORM` and `KDA_ROOT`
for the child process. `KDA_ROOT` is the checkout that launched the stage; a
stage script that needs a second KDA call (for example the clock handshake)
uses `"$KDA_ROOT/scripts/kda.py"` rather than a hard-coded checkout path.

Each stage script sources `scripts/kda_guard.sh` and refuses a formal run that
was not started by the matching KDA stage:

```bash
# scripts/kda_guard.sh — source from build.sh, validate.sh and benchmark.sh.
require_kda_stage() {
  stage=$1 run_id=$2 log_name=${3:-$1}
  case "$run_id" in run_dev*) return 0 ;; esac
  if [ "${KDA_STAGE:-}" != "$stage" ]; then
    echo "formal run $run_id requires: kda.py run --stage $stage" >&2
    exit 6
  fi
  case "${KDA_LOG_DIR:-}" in
    */runs/"$run_id"/"$log_name") ;;
    *) echo "KDA_LOG_DIR does not end with runs/$run_id/$log_name" >&2; exit 6 ;;
  esac
}
```

`benchmark.sh` calls `require_kda_stage benchmark "$RUN_ID" benchmark_log`
because its log directory is `benchmark_log/`, kept apart from the
`benchmark.json` evidence file; build and validate use the default log name.
`validate.sh` additionally refuses unless `runs/<run_id>/build/artifacts.json`
and `runs/<run_id>/build/command.json` exist and the build command exited 0.
`benchmark.sh` applies the same check to `runs/<run_id>/validate/` before the
stale-binary check. This makes `bash scripts/build.sh run_001` fail instead of
producing a formal run with no stage evidence. Both the KDA-stage guard and
the predecessor-evidence check exempt `run_dev*`: a development stage may be
invoked directly, but it must create its own log directory (`mkdir -p`) and
is never cited as formal evidence.

Stage scripts are shell code: do not name a variable `GROUPS` (bash's
group-id array) — use `ABBA_GROUPS`. `correctness.json` lives at the run
root, not under `validate/`; the benchmark predecessor check reads that path.

### Evaluator isolation task package

An evaluation task may put its evaluator outside the agent workspace. Pass
`--task-package PATH` to `kda.py run` and `check-benchmark`: KDA verifies
`package.json` hashes for the read-only `task.yaml`, evaluator files and
optional `held_out.json`, refuses a package inside the workspace, exports
`KDA_TASK_PACKAGE` and `KDA_WORKSPACE` to the stage, and records the package
id/hashes in the attempt ledger. The agent writes only its kernel/build and
run records; the package owns the reference, validate/benchmark scripts,
tolerance, negatives and held-out workloads. `--workspace-manifest` plus the
package allowlist reject changes outside the allowed paths; `--ledger PATH`
writes an append-only attempt record outside the workspace; and
`--require-correctness runs/<id>/correctness.json` on the benchmark stage
refuses a missing or failing correctness document. The package `task.yaml`
`benchmark.ab_frozen` and workload set are checked against `benchmark.json`.

### Hash chain

- `build.sh <run_id>` reads `runs/<run_id>/candidate.txt`, builds
  `runs/<run_id>/build/runner`, and writes `build/source.sha256`,
  `build/binary.sha256` and `build/manifest.json`. The build stage declares
  the manifest with `--expect-json` and the hashes plus the runner with
  `--artifact`; a missing or malformed manifest fails the stage with exit 5
  before any correctness run.
- `validate.sh <run_id>` copies both hashes into `correctness.json` and sets
  `pass`; it fails if either build hash is missing or the build stage evidence
  is absent.
- `benchmark.sh <run_id>` reads `runs/<run_id>/correctness.json`, requires
  `pass: true`, and fails if its `binary_sha256` (after stripping an optional
  `sha256:` prefix) differs from `runs/<run_id>/build/binary.sha256`. It
  records `correctness_run` and `correctness_binary_sha256` in
  `benchmark.json`. A rebuild requires a new validate run; a benchmark on a
  different binary is invalid evidence.

## Evidence schemas

The KDA stages declare these files with `--expect-json`. The task owns their
contents; the schemas below are the minimum. Extra metrics are allowed.
`source_sha256` and `binary_sha256` are 64 lowercase hex characters; comparison
strips an optional `sha256:` prefix.

### `runs/<run_id>/build/manifest.json`

Declared by the build stage with `--expect-json`; a missing or malformed
manifest fails the build.

```json
{
  "run_id": "run_001",
  "candidate_id": "candidate_001",
  "source_sha256": "<64 lowercase hex>",
  "binary_sha256": "<64 lowercase hex>",
  "build_command": "<exact compile/link line>",
  "compiler": "<cucc/mxcc version>",
  "sdk_version": "<MACA version>",
  "device": {
    "visibility": "CUDA_VISIBLE_DEVICES=<n>",
    "pci_bus_id": "<from probe.selected_device>"
  }
}
```

The build stage also declares `source.sha256`, `binary.sha256` and the measured
`runner` with `--artifact`, so their hashes/sizes are recorded in the stage's
`artifacts.json`. `source_sha256` covers the source set, `binary_sha256`
covers `runs/<run_id>/build/runner`, and the manifest names the exact build.
Extra manifest fields are allowed.

### `runs/<run_id>/correctness.json`

```json
{
  "run_id": "run_001",
  "candidate_id": "candidate_001",
  "tolerance_basis": "<same string as task.yaml>",
  "source_sha256": "<64 lowercase hex; from runs/<run_id>/build/source.sha256>",
  "binary_sha256": "<64 lowercase hex; from runs/<run_id>/build/binary.sha256>",
  "pass": true,
  "workloads": [
    {
      "name": "main",
      "pass": true,
      "max_abs": 0.0,
      "max_rel": 0.0,
      "rmse": 0.0,
      "cosine": 1.0,
      "normalized_margin": 0.0,
      "non_finite": 0
    }
  ],
  "negatives": [
    {"name": "<case>", "rejected": true, "evidence": "<observed error or status>"}
  ],
  "invariants": [
    {"name": "inputs_unchanged", "pass": true},
    {"name": "repeat_calls_bit_equal", "pass": true}
  ],
  "device": {
    "visibility": "CUDA_VISIBLE_DEVICES=<n>",
    "pci_bus_id": "<from probe.selected_device or a device query>"
  }
}
```

The baseline correctness run calibrates the provisional tolerance; the frozen
value must be recorded before any candidate is timed.

### `runs/<run_id>/benchmark.json`

```json
{
  "run_id": "run_001",
  "candidate_id": "candidate_001",
  "unit": "ms",
  "baseline_class": "<from task.yaml>",
  "comparison": "same source/build/binary/environment/workload",
  "source_sha256": "<64 lowercase hex>",
  "binary_sha256": "<64 lowercase hex>",
  "correctness_run": "run_001",
  "correctness_binary_sha256": "<must equal binary_sha256>",
  "workloads": [
    {
      "name": "main",
      "median_ms": 0.0,
      "min_ms": 0.0,
      "max_ms": 0.0,
      "samples": [0.0],
      "window_ms": [0.0],
      "baseline_median_ms": 0.0,
      "baseline_min_ms": 0.0,
      "baseline_max_ms": 0.0,
      "baseline_samples": [0.0],
      "baseline_window_ms": [0.0],
      "aa_measured_pct": 0.0,
      "aa_threshold_pct": 0.0,
      "speedup": 0.0,
      "burst": 64,
      "burst_candidate_min": 32,
      "burst_baseline_min": 64,
      "kernel_launches_per_call": {"candidate": 1, "baseline": 2},
      "clock_before_mhz": 1125.0,
      "clock_after_mhz": 1125.0
    }
  ],
  "device": {
    "visibility": "CUDA_VISIBLE_DEVICES=<n>",
    "pci_bus_id": "<from probe.selected_device or a device query>"
  }
}
```

`run_id`, `candidate_id`, `unit`, `baseline_class`, `comparison`,
`source_sha256`, `binary_sha256`, `correctness_run`,
`correctness_binary_sha256`, `device`, `burst` and the per-workload metrics
shown above are required. `window_ms`/`baseline_window_ms` are the raw
per-window durations of the two arms; they are required when the benchmark
stage passes `--window-floor-ms F` with F above the schema 0.2 ms floor, and
the check enforces F on their minima. `correctness_binary_sha256` must equal
`binary_sha256`; `speedup` must equal `baseline_median_ms / median_ms` within
1%.

`burst` is the one timed burst shared by both arms; `burst_candidate_min` and
`burst_baseline_min` are each arm's calibration minimum, and `burst` must be
at least their maximum. If the A/A gate forces a larger window, raise `burst`
and re-time both arms; keep the minima. `kernel_launches_per_call` is launches
per operator call, not the timed burst. Record only `burst`,
`burst_candidate_min`, `burst_baseline_min` and `kernel_launches_per_call`;
the old aliases (`burst_shared`, `launches_per_iteration`, `burst_candidate`,
`burst_baseline`, `candidate_burst`, `baseline_burst`) are not in the schema.

`aa_measured_pct` is the observed A/A noise: per ABBA group, the absolute
percent difference between the two same-arm windows; take the median per arm
and report the larger. `aa_threshold_pct` is the gate declared in
`docs/plan.md` before the baseline, identical across runs. If the measured
value exceeds it, the run is invalid (re-time or mark the workload not
comparable); never widen the gate. Do not put the threshold in the measured
field.

Each workload records `clock_before_mhz` after warm-up and before the first
timed window, and `clock_after_mhz` after the last window while warm;
`clock_idle_mhz` is optional and `clock_state` may repeat the class. Readings
are idle <=500 MHz, intermediate 500-899 MHz, boost >=900 MHz. Both
timed-region readings must be boost and within 10% of the larger; an idle or
intermediate reading means the region was not at steady state, so re-time. A
post-exit sample can catch the boost-to-idle decay; do not use it as the
"after" value. A top-level `clock` object may carry the `kda.py clock`
snapshots.

When the runner and sampler are separate processes, use the marker handshake:
remove `clock_before.*`/`clock_after.*`, record
`FRESH_AFTER=$(date +%s.%N)`, start the runner, and have it touch
`clock_before.ready` after warm-up and spin on `clock_before.go` while it
keeps the measured workload running. The script runs `kda.py clock
--wait-for .../clock_before.ready --release .../clock_before.go
--fresh-after "$FRESH_AFTER" --output .../clock_before.json`; the runner then
starts the timed windows and repeats the handshake after the last window. The
cutoff accepts a READY touched by the current runner and rejects an earlier
marker; the runner's spin needs its own timeout. A runner that reads the same
`mx-smi --show-clock` values in-process may record the numeric fields
directly.

`samples`, `min_ms` and `max_ms` are per-operator-call times (window elapsed /
shared burst). Record `window_ms` and `baseline_window_ms` for both arms; every
window must be at least 0.2 ms. `--window-floor-ms F` enforces the frozen floor
F (2-4 ms for launch-bound 3% gates) on the raw arrays and requires them: with
F above 0.2 ms, a workload without both arrays fails the stage. A per-call
`samples` array cannot substitute, because a wrong burst divisor would move the
floor. A per-output task may nest metrics under the output name, set the
top-level `normalized_margin` to the maximum across outputs, and keep the
top-level `pass`; a task may add `baseline_workloads` and an in-process `duel`
object (additional evidence, not a replacement for the frozen baseline
comparison). A top-level or per-workload `valid: false` fails the check.

The benchmark stage runs with `--check-benchmark`, which validates the
document, enforces `--window-floor-ms`, and writes `evidence_check.json` into
`benchmark_log/`. A violation fails the stage with exit 5; fix the evidence
and re-run, do not remove the flag or bypass the check.

### `candidates.jsonl` and `benchmark.csv`

```json
{
  "candidate_id": "candidate_001",
  "parent": "baseline",
  "source_hash": "sha256:...",
  "platform": "metax",
  "chip": "C500",
  "sdk_version": "...",
  "compiler_version": "...",
  "language": "cuda_cpp",
  "build_command": "...",
  "binary_sha256": "...",
  "baseline_class": "simt-reference",
  "tolerance_basis": "...",
  "correctness": "pass",
  "benchmark_run": "run_001",
  "profile_run": null,
  "decision": "keep | revise | reject",
  "reason": "..."
}
```

One JSON object per line; use the same field names in every task. A baseline
candidate uses `parent: "none"` (or `"baseline"`), not a missing field.
`source_hash` may carry a `sha256:` prefix; `binary_sha256` is bare
64-character lowercase hex.

`benchmark.csv` header:

```csv
run_id,candidate_id,workload,baseline_class,median_ms,min_ms,max_ms,aa_measured_pct,aa_threshold_pct,speedup,notes
```

The CSV records formal runs only; do not append `run_dev*` rows.

For a gather/reduce operator with a lengths vector, state the distribution used
by the benchmark and by the negative matrix. A negative that ignores lengths is
a no-op when every length equals the sequence length, so judge it on a mixed
pattern too.

Without `--check-benchmark`, the wrapper only checks that every declared JSON
parses and every declared artifact exists; with it, the benchmark document is
validated against the schema above. Every stage script must still validate its
own output before exiting 0: required keys, 64-hex hashes, the device block,
`pass`, and the hash chain to the previous stage. Refuse to exit 0 when that
self-check fails.

numpy has no bf16 dtype. When the reference is numpy, agree on a raw-bit
convention (uint16 payload bits plus an explicit unpack) and use it for both
input generation and the reference, so the reference sees the same bf16
values as the kernel. Record the convention in `docs/plan.md`; it is part of
correctness, not an implementation detail.

## Freeze rules

1. **Draft before formal timing.** Exploratory `run_dev*` code and profiling
   may precede the draft; `docs/draft.md` and `docs/plan.md` must exist before
   the first formal candidate benchmark.
2. **Tolerance basis is frozen before candidate timing.** Choose it from the
   dtype, accumulation and the baseline's observed error distribution. If a
   candidate forces a change, record a new plan version and the reason; never
   silently widen the tolerance.
3. **Baseline class and comparison are frozen.** A SIMT reference is a valid
   baseline only when labeled `simt-reference`; a ratio against it is not a
   tuned-library comparison.
4. **Negatives must discriminate.** Size the negative so its error exceeds the
   frozen tolerance at the main workload scale. If the workload cannot
   discriminate, state that limitation in `docs/plan.md` and add a
   larger-scale negative.
5. **Device provenance is physical and logical.** Record the visibility
   variable and `pci_bus_id`. `mcGetDevice()` alone reports the logical index.
6. **One formal identity at a time.** A candidate may contain multiple kernels
   selected by shape; one formal run still has one candidate id, one binary and
   one correctness/benchmark pair. Keep the previous candidate's evidence and
   parent link; a newer build does not automatically supersede an older one.
   A baseline candidate records `parent: "none"` (or `"baseline"`).
7. **A rebuild invalidates correctness.** `correctness.json` and
   `benchmark.json` for one run must name the same source and binary hashes.
   `benchmark.sh` refuses a stale binary; do not bypass it.
8. **Cross-run comparisons are not automatic.** Compare candidates in one
   process (incumbent vs challenger ABBA) when clock drift exceeds the A/A
   noise; otherwise report the runs as not comparable. Do not compare medians
   from separate processes as if they were one benchmark.
9. **The A/A threshold is declared, not discovered.** Write the per-workload
   threshold in `docs/plan.md` before the first formal candidate benchmark; use
   the same number in every later run. A measured A/A above it invalidates the
   run: increase the shared burst/window or mark the workload not comparable.
   Never widen the gate after seeing a candidate.
10. **Formal runs are KDA runs.** Formal runs (any unique `run_*` id outside
    `run_dev*`) are produced only by the `task.yaml` stage commands; the
    scripts refuse a direct formal invocation. `run_dev*` is exempt development
    evidence and is never cited as a formal result.

## Checklist index

- [Task modeling](checklists/task-modeling.md) — turn the request into the
  frozen `task.yaml`, tolerance basis, negatives and stop conditions.
- [Retrieval](checklists/retrieval.md) — query the Wiki through its scripts,
  record template/archetype ids, never edit the Wiki.
- [Diagnosis](checklists/diagnosis.md) — separate measured observations from
  hypotheses; check the diagnosis record and keep raw artifacts.
- [Benchmark](checklists/benchmark.md) — the correctness/hash/clock/A-A gate
  before a number is called valid.
- [Recovery](checklists/recovery.md) — preserve failures, classify the cause,
  retry without widening a gate, stop at the blocker budget.

## Profiler diagnosis binding

Profiling is evidence collection, not a promotion gate. Run it after a
candidate's correctness passes, around the measured runner command, and keep
the raw output:

```bash
python3 "$KDA/scripts/kda.py" profile --platform metax --tool mctracer \
  --device "$DEVICE" --output-dir runs/$RUN_ID/profile \
  -- "$PWD/runs/$RUN_ID/build/runner" <runner arguments>
```

Write `runs/$RUN_ID/profile/diagnosis.json` with `tool` (`mx-smi`,
`mctracer` or `mxprof`), `scope`, `observed` (each metric with its tool and an
existing raw artifact under the profile directory), `hypothesis`,
`evidence_refs` and `next_experiments` (each with a distinct candidate cause
and what would distinguish it), then validate and keep the check document:

```bash
python3 "$KDA/scripts/kda.py" check-diagnosis \
  --diagnosis runs/$RUN_ID/profile/diagnosis.json \
  --profile-dir runs/$RUN_ID/profile \
  --output runs/$RUN_ID/profile/diagnosis_check.json
```

`profile --diagnosis FILE` performs the same check when the diagnosis is
already prepared for a repeat attempt; the check path is recorded in
`profile.json` and `diagnosis_check.json`. A tool that is missing, unreachable
or unsupported reports `manual_required`, `unavailable` or `failed`; never
fabricate a metric. NCU counter names and invented roofline denominators are
rejected by the checker. See the diagnosis checklist for the full rules.

## Wiki starting point

Query the pinned submodule before writing a kernel:

```bash
python3 /mnt2/kezengxiang/inference/kerenl/kda/skills/MetaX-KernelWiki/scripts/query.py \
  "<operator> <dtype>" --chip c500 --compact
```

Operator implementation templates are optional references. If one matches,
record its id and the kernel-archetype card in `docs/draft.md`; a novel design
is equally valid. Record the design rationale either way. Do not copy Wiki
prose into the task workspace.

## Stop conditions

- `time_budget_min` and `blocker_min` come from `task.yaml`. Past the blocker
  budget, record the exact blocker in `STATUS.md` and task-local
  `KDA_ISSUES.md`, keep the best evidence and stop.
- A correctness failure never promotes a candidate.
- A benchmark is comparable only with the same source hash, build command and
  environment; otherwise say so.
- A profiling failure is not a kernel failure; record it and continue.
- Never fabricate profiler evidence or a benchmark number.
- Never widen a frozen tolerance, A/A threshold or window floor; fix the
  evidence or stop.
- Do not attribute a failure to hardware before the reference and harness have
  passed their own self-checks.

## Final report

`STATUS.md` must contain: what was implemented, the exact commands, correctness
and benchmark results with evidence paths, candidate decisions and reasons,
blockers, and the KDA adaptation problems observed. Copy the problems to a
task-local `KDA_ISSUES.md` as they occur; do not rewrite them after the fact.
