# Agent Flow — MetaX Kernel Work

KDA MetaX is a repeatable loop for agent-driven MetaX MACA kernel work: explore
the task and the knowledge base, implement, validate, measure, decide and
record. The loop is guidance, not a mechanical state machine; the hard
constraints below always apply.

## Hard Constraints

1. **Correctness first.** A candidate that fails its correctness matrix never
   promotes.
2. **Comparable benchmark only.** A performance claim requires the same source,
   build command, binary, environment and workload, both arms in one clock
   class; otherwise it is reported as not comparable. Both arms use the same
   burst and the declared A/A threshold.
3. **Evidence before knowledge.** Nothing becomes "verified knowledge" without
   recorded evidence. Wiki write-back is a separate, reviewed step.
4. **Formal evidence is KDA evidence.** Formal runs (any unique `run_*` id,
   e.g. `run_001`) come from the `task.yaml` stage commands; a direct
   `bash scripts/...` run is development.
5. **Thresholds are declared, not discovered.** The A/A threshold is frozen in
   `docs/plan.md` before the first formal candidate benchmark and never
   widened after seeing a candidate.

## Loop

```text
Task Contract
      |
      v
Inspect workspace + query MetaX-KernelWiki
      |
      v
Probe environment (scripts/kda.py probe)
      |
      v
Inspect baseline
      |
      v
docs/draft.md  ->  docs/plan.md
      |
      v
Implement candidate
      |
      v
Build (scripts/kda.py run --stage build)
      |
      v
Correctness (scripts/kda.py run --stage validate)
      |
      v
Benchmark (scripts/kda.py run --stage benchmark)
      |
      v
Profile when needed (scripts/kda.py profile)
      |
      v
Keep / Revise / Reject
      |
      v
Record evidence
      |
      v
Promote validated knowledge (reviewed)
```

The agent may reorder research, decide whether profiling is needed, explore
several directions in parallel or specialize by shape. Only the hard
constraints are fixed.

## Stage Completion

Each stage ends on a checkable condition; the next stage starts only when it
holds.

| Stage | Done when |
| --- | --- |
| Probe | `environment.json` exits 0 and names the chip, device visibility, SDK and compiler. |
| Draft | `docs/draft.md` records the inspected baseline, ranked directions and the evidence needed to promote or reject. |
| Plan | `docs/plan.md` freezes tolerances, comparison method, A/A gates and stop conditions before the first formal candidate benchmark; exploratory dev data may inform it. |
| Build | The run-scoped `manifest.json`, `source.sha256`, `binary.sha256` and the measured `runner` are declared and consistent. |
| Validate | `correctness.json` passes with the declared negatives and invariants, and names the same binary hash as the build. |
| Benchmark | `benchmark.json` passes `--check-benchmark`: A/A at or below the frozen gate, a valid clock class, the window floor met and one shared burst. |
| Profile | When profiling is needed, `profile/profile.json` records the status; a PROFILE failure is recorded, never scored as a kernel result. |
| Decision | `candidates.jsonl` has one record with Keep/Revise/Reject and the reason. |

## Task Workspace Template

New workspaces are copied from `prompts/task-workspace.md`. It fixes the
contract fields, the evidence schemas (`correctness.json`, `benchmark.json`,
`candidates.jsonl`, `benchmark.csv`), the four stage scripts and the stop
conditions. The template is a contract, not a harness: the task owns its
commands and operator-specific checks.

## Task Contract

Each task workspace states:

- `task`: name, objective and run-id convention.
- `target`: `platform: metax`, `chip`, `device_visibility`,
  `sdk_version: detect`, `compiler_version: detect`.
- `kernel`: operator, language (`cuda_cpp`, `mctlass`, `triton`, `tilelang`),
  dtype, layouts, workloads.
- `baseline`: `class` (`simt-reference`, `library-baseline`,
  `tuned-library`), source and exact command.
- `correctness`: reference, comparison, `tolerance_basis`, tolerances,
  negative cases and invariants.
- `benchmark`: method, unit, windows, declared A/A thresholds, clock-class/
  sampling policy and comparison class.
- `commands`: the exact KDA stage invocations (build takes `$RUN_ID` and
  declares the manifest, both hash files and the measured runner;
  validate/benchmark declare their JSON with `--expect-json`). A bare
  `bash scripts/...` run is development, not stage evidence; the scripts
  enforce `KDA_STAGE`/`KDA_LOG_DIR` and predecessor-stage evidence for formal
  runs.
- `evidence`: the declared `correctness.json`, `benchmark.json`,
  `candidates.jsonl`, `benchmark.csv`, run-scoped build hashes and stage-log
  paths.
- `acceptance`: correctness requirement, benchmark requirement, optional
  performance target, regression policy.
- `stop_conditions`: time budget, blocker policy and what to record on stop.

`platform` and `language` are independent dimensions: the same MetaX backend
runs mcTlass, mcTriton or TileLang tasks; their build commands come from the
task, not from a new backend.

## Draft and Plan

- `docs/draft.md`: baseline state, validation path, risks/unknowns, ranked
  candidate directions, first steps, exact commands, evidence required to
  promote/revise/reject.
- `docs/plan.md`: the executable plan with frozen semantics, shapes,
  tolerances, measurement method, gates and thresholds.

Exploratory `run_dev*` code and profiling may precede the draft. `docs/draft.md`
and `docs/plan.md` must exist before the first formal benchmark; do not freeze
thresholds after seeing candidate data.

Freeze before timing: `tolerance_basis`, `baseline_class`, the comparison
method, the per-workload A/A thresholds and the regression thresholds. If a
candidate forces a change, record a new plan version and the reason. A
measured A/A above its declared threshold invalidates the run; increase the
shared burst/window or mark the workload not comparable, and never widen the
gate after seeing a candidate. Sample the XCORE clock after warm-up and
before the first timed window, and again while warm after the last; classify
<=500 MHz idle, 500-899 intermediate, >=900 boost, and require one class with
<=10% spread. A ratio spanning classes is not comparable. Prefer >= 2 ms
windows for a 3% gate on launch-bound work. Size negatives so they exceed the
frozen tolerance at the main workload scale; if a workload cannot
discriminate, state the limitation and add a larger-scale negative. Record
both the visibility variable and `pciBusID`; `mcGetDevice()` is only the
logical index.

## Evidence and Failure Classification

Every run writes into `runs/<run_id>/`:

```text
runs/<run_id>/
├── candidate.txt        # candidate_id and kernel variant for this run
├── environment.json     # for run_000, from scripts/kda.py probe; copy or re-probe per run
├── build/
│   ├── command.json     # latest attempt, written by command_runner
│   ├── artifacts.json   # when --artifact/--expect-json is used
│   ├── stdout.log
│   ├── stderr.log
│   ├── attempts.jsonl   # one line per attempt (exit, duration, declared hashes)
│   ├── attempts/        # earlier attempts: KDA files + declared/ JSON copies
│   ├── source.sha256    # task-produced, exact source set
│   ├── binary.sha256    # task-produced, measured runner
│   ├── runner           # measured binary, declared with --artifact
│   └── manifest.json    # candidate, build command, hashes, environment
├── validate/
│   ├── command.json
│   ├── artifacts.json
│   ├── stdout.log
│   ├── stderr.log
│   ├── attempts.jsonl
│   └── attempts/
├── benchmark_log/
│   ├── command.json
│   ├── artifacts.json
│   ├── evidence_check.json  # written by --check-benchmark
│   ├── stdout.log
│   ├── stderr.log
│   ├── attempts.jsonl
│   ├── attempts/
│   └── clock_*.json   # optional kda.py clock snapshots
├── correctness.json     # task-produced, full-output comparison + hashes + pass
├── benchmark.json       # task-produced, raw samples + hashes + correctness_run
└── profile/
    ├── raw/             # tool raw output
    ├── profile.log
    ├── profile.json     # status / returncode / message
    └── summary.md
```

Every `kda.py run` is one attempt. The latest attempt stays at the log
directory root; before a retry, the previous attempt's KDA-owned files
(`kda_attempt.json`, `command.json`, `stdout.log`, `stderr.log`,
`artifacts.json`, `evidence_check.json`) are moved to
`attempts/attempt_NNN/`, and
`attempts.jsonl` gets one summary line (attempt, exit code, duration,
timeout, declared hashes, benchmark-check problems). Every declared
`--expect-json` file is copied to `attempts/attempt_NNN/declared/` before the
retry can overwrite the run-root evidence. A failed attempt therefore remains
diagnosable without task-side `*_fail1/2` copies, and the latest attempt is
still the predecessor-evidence source for later stages.

The ledger line also carries a `provenance` block: `agent_commit` and
`agent_dirty` from the KDA checkout, `prompt_sha256` over the KDA prompt
files, `tool_sha256` over the KDA tool modules, `evaluator_sha256` over the
benchmark checker and clock/window gate plus any `--evaluator-file PATH`
declared by the task, and the probe environment snapshot's hash and compact
fields (chip, device, SDK, compiler, driver, torch). Provenance is
observation, not a gate: a missing file or a failed git command is recorded
in `errors`, not turned into a stage failure. `--evaluator-file` is
repeatable and makes task-side reference/timer drift visible; it does not
isolate or freeze the file.

`kda.py run --expect-json <path>` parses a declared JSON artifact and records
its sha256/size, freshness and attempt-scoped copy in the stage's
`artifacts.json`; a missing, stale or malformed file fails the stage with exit
5. A declared JSON must be written during that stage, not reused from an
earlier run. `--artifact <path>` records any produced file (binary, log,
build manifest) the same way. Relative paths resolve against `--cwd`. Declare
the evidence the task contract promises, including failing evidence with
`valid: false`; do not rely on the command's exit code alone.

On the benchmark stage, `--check-benchmark` also validates the declared JSON
against the evidence contract: identity and hash chain, device provenance,
per-workload numbers and speedup, the A/A gate, one shared `burst` at or above
the per-arm calibration minima, the boost-class clock samples and the window
floor. Both minima are required: a missing `burst_candidate_min` or
`burst_baseline_min` is a violation, not a skipped comparison. When the
wrapper runs with `--device N`, the document's `device.visibility` must name
N (`CUDA_VISIBLE_DEVICES=N` or `MACA_VISIBLE_DEVICES=N`); `check-benchmark
--device N` applies the same binding to an archived document. `--window-floor-ms F`
raises the floor from the schema 0.2 ms to the task's frozen gate (for
example 2.0); a frozen floor requires the raw `window_ms` and
`baseline_window_ms` arrays for both arms and checks their minima, so per-call
`samples` cannot hide a short window. It writes `evidence_check.json` beside
the stage logs, including the floor and expected device used, and fails with
exit 5 on a violation. `kda.py check-benchmark --benchmark <path>
[--window-floor-ms F] [--device N]` runs the same check on an archived
document. The benchmark log directory is
`benchmark_log/`, so it cannot be confused with the `benchmark.json` evidence
file.

`--device N` pins `CUDA_VISIBLE_DEVICES` and `MACA_VISIBLE_DEVICES` for
`probe`, `clock` and `run`, and adds `KDA_DEVICE` to the stage environment. It
is the only supported way to select the device for a formal stage; do not rely
on the ambient environment. When `--device` is given, `clock` and `probe` fail
with exit 3 if the backend cannot resolve that single device.

`kda.py clock --wait-for PATH --release PATH --timeout S` is the warm-state
handshake: it blocks until the runner touches `PATH`, samples, then touches
the release marker. The runner keeps the measured workload running while it
spins on the release marker (with its own timeout). Both paths must be fresh.
The stage script removes `*.ready`/`*.go`, records an epoch after the removal,
and passes it as `--fresh-after EPOCH`; `clock` then treats only a marker
older than that cutoff as stale. A READY touched by the current runner before
the sampler process starts is accepted because its mtime is after the cutoff,
which removes the startup race. Without `--fresh-after`, any pre-existing
marker is refused (the v9 behavior), so a caller that skips the cutoff may see
a false stale error. A stale READY would sample before the warm state and a
stale GO would release the runner early.

`kda.py run` sets `KDA_STAGE`, `KDA_LOG_DIR`, `KDA_PLATFORM`, `KDA_ROOT` and,
when pinned, `KDA_DEVICE` for the stage script. `KDA_ROOT` names the checkout
that launched the stage, so a stage script can call `"$KDA_ROOT/scripts/kda.py"`
without hard-coding the path. The scripts source `scripts/kda_guard.sh` and
refuse a formal run (any `run_*` id outside `run_dev*`) unless the stage
values match the stage and run id; `validate.sh` and `benchmark.sh` also
require the predecessor stage's
`artifacts.json` and a zero exit in its `command.json`. Development runs
(`run_dev*`) are exempt.

A task may use a harness-owned read-only evaluator package outside the
workspace. `kda.py run --task-package DIR` verifies the package manifest and
hashes, exports `KDA_TASK_PACKAGE`/`KDA_WORKSPACE`, and records the package
identity in the attempt ledger. The agent writes only kernel/build and run
records; the package owns the reference, validate/benchmark, tolerances,
negatives and held-out workloads. `--workspace-manifest` with the package
allowlist rejects edits outside the allowed paths; `--ledger` writes the
append-only attempt record outside the workspace; `--require-correctness`
makes the benchmark stage refuse a missing or failing correctness document.
The package `task.yaml` is the frozen contract for
`--check-benchmark`.

`build.sh <run_id>` writes the source and binary hashes, the measured runner
and `manifest.json` into `runs/<run_id>/build/`; the build stage declares the
manifest with `--expect-json` and both hash files plus the runner with
`--artifact`, so a missing or malformed manifest fails the stage.
`validate.sh` copies the hashes into `correctness.json`; `benchmark.sh`
refuses to run unless the passing `correctness.json` names the same binary. A
rebuild therefore requires a new validate run. The benchmark JSON records
`correctness_run` and `correctness_binary_sha256` so the chain is
machine-checkable. `aa_measured_pct` is this run's observed A/A noise;
`aa_threshold_pct` is the per-workload gate declared in `docs/plan.md`, the
same number in every run; do not conflate them and do not widen the gate when
the measured value exceeds it.

| Class | Examples | Handling |
| --- | --- | --- |
| ENV | SDK path, device invisible, missing library | fix environment; do not optimize |
| BUILD | compile, link, ABI | locate the build problem |
| LOAD | extension import | check Python/Torch/ABI |
| RUNTIME | crash, hang, OOM, trap | fix the runtime error first |
| CORRECTNESS | numeric or boundary error | fix correctness before timing |
| PERF | no improvement or regression | re-analyze; record the decision |
| PROFILE | permission, RPC, counter failure | record; do not misjudge the kernel |

## Candidate Record

`candidates.jsonl` keeps one record per candidate with at least:

```json
{
  "candidate_id": "candidate_001",
  "parent": "baseline",
  "source_hash": "sha256:...",
  "platform": "metax",
  "chip": "C500",
  "sdk_version": "...",
  "compiler_version": "...",
  "language": "mctlass",
  "build_command": "...",
  "correctness": "pass",
  "benchmark_run": "run_001",
  "profile_run": "profile_001",
  "decision": "keep",
  "reason": "..."
}
```

## Promotion Rule

Promote only when the candidate satisfies the task contract and has evidence
that it improves or preserves the target metric. Record rejected candidates
with their reason. A newer implementation does not automatically supersede an
older one: scope the comparison by chip, dtype, shape, SDK and test coverage.
