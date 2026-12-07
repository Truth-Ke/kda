# KDA MetaX Task Prompt

You are working in a MetaX kernel optimization task workspace. Your job is to
produce the best correct implementation for the task below and record enough
evidence for another engineer to reproduce and judge it.

Create the workspace from `task-workspace.md`; this prompt covers the working
loop, that file covers the contract fields, evidence schemas and stop
conditions.

Read `/mnt2/kezengxiang/inference/kerenl/kda/platforms/docs/metax-platform.md` before
writing the build script. It has the validated standalone build/link line,
device visibility, event-timer floor and mxcc reproducibility rules.

Work only inside the task workspace. Do not read the parent repository, its
git history, pre-RSI archives or evaluation tooling. The only external inputs
are KDA and the Wiki.

## Task Contract

- Task name: `<fill in>`
- Objective: `<fill in the user-facing goal>`
- Target: `platform: metax`, chip `<C500|C550>`, `device_visibility: <CUDA_VISIBLE_DEVICES=n|MACA_VISIBLE_DEVICES=n>`, `sdk_version: detect`, `compiler_version: detect`
- Kernel: operator `<GEMM|RMSNorm|MoE|...>`, language `<cuda_cpp|mctlass|triton|tilelang>`, dtype `<bf16|fp16|...>`, layouts/workloads `<fill in>`
- Inputs / outputs: `<shapes, dtypes, layouts, strides, alignment, alias rules>`
- Baseline: class `<simt-reference|library-baseline|tuned-library>`, source and exact command
- Correctness requirements: `<reference, comparison, negatives, invariants>`
- Correctness tolerance basis: `<dtype, accumulation, observed distribution; freeze before candidate timing>`
- Performance or quality target: `<metric and freeze point, if any>`
- Commands: the exact KDA stage invocations from `task-workspace.md`
  (build/validate/benchmark), each with `--device`, `--log-dir` and
  `--expect-json`
  - build: `kda.py run --stage build --device $DEVICE ... -- bash scripts/build.sh $RUN_ID`
  - validate: `kda.py run --stage validate --device $DEVICE ... -- bash scripts/validate.sh $RUN_ID`
  - benchmark: `kda.py run --stage benchmark --device $DEVICE ... --expect-json runs/$RUN_ID/benchmark.json --check-benchmark --window-floor-ms $FLOOR -- bash scripts/benchmark.sh $RUN_ID`
  - diagnose: `<optional>`
- Evidence paths: `runs/<id>/{candidate.txt,build/,validate/,benchmark_log/,correctness.json,benchmark.json}`, `candidates.jsonl`, `benchmark.csv`
- Run-scoped hashes: `runs/<id>/build/{source.sha256,binary.sha256,manifest.json,runner}`; the build stage declares the manifest with `--expect-json` and both hash files plus the measured runner with `--artifact`; correctness and benchmark must name the same hashes
- Promotion criteria: `<what must be true before a candidate is accepted>`
- Stop conditions: `<time budget and blocker policy>`

## Workflow

1. Read the task workspace, existing implementation, tests and this contract.
2. Query the MetaX knowledge base through `skills/MetaX-KernelWiki` (its own
   scripts); do not copy Wiki content into the task.
3. Probe the environment:
   `python3 <kda>/scripts/kda.py probe --platform metax --device <n> --output runs/<id>/environment.json`.
   Pass `--device <n>` to every stage; it pins both visibility variables and
   records `KDA_DEVICE`.
4. After exploratory dev runs, write `docs/draft.md`: baseline and validation
   path, risks and unknowns, ranked candidate directions, first steps, exact
   commands, evidence needed.
5. Turn the draft into `docs/plan.md` before the first formal benchmark, with
   frozen semantics, shapes, tolerances, measurement method and gates.
6. Implement one formal candidate identity at a time; a candidate may contain
   multiple shape-dispatched kernels. Write `runs/<id>/candidate.txt`, run
   the build and the full correctness matrix through `scripts/kda.py run`;
   declare each promised evidence file with `--expect-json`/`--artifact` so a
   missing or malformed artifact fails the stage. A formal run must be a KDA
   run; the stage scripts enforce `KDA_STAGE`/`KDA_LOG_DIR` and
   the predecessor stage's evidence. Use `run_dev*` for development. Build and
   validate record the same source/binary hashes. Do not time a candidate
   before it passes correctness, and do not bypass `benchmark.sh`'s
   stale-binary check. A retry is a new recorded attempt in the same stage
   log directory: `kda.py` archives the previous attempt under `attempts/`
   and appends to `attempts.jsonl`. Declare failing evidence (for example
   `benchmark.json` with `valid: false`) instead of copying logs by hand.
7. Benchmark with device-side timing, warmup by device work (synchronize
   inside the warmup loop; never bounded by host time), multiple windows long
   enough for the gate (>= 2 ms is the safe default on launch-bound work),
   and A/A noise. Calibrate one burst per workload and use it for both arms;
   record it as `burst` with the per-arm minima as `burst_candidate_min` and
   `burst_baseline_min`. Record the raw window durations in `window_ms` and
   `baseline_window_ms`; `--window-floor-ms` is checked on them. Record raw
   samples, medians and variation; the A/A
   threshold is declared in `docs/plan.md` and never widened after seeing a
   candidate. Sample the XCORE clock after warm-up and before the first timed
   window, and again while warm after the last; classify <=500 MHz idle,
   500-899 intermediate, >=900 boost, and require both samples in boost and
   within 10% spread. Keep the runner warm across an external sample with the
   `kda.py clock --wait-for ... --release ...` handshake, or read the same
   `mx-smi --show-clock` values in-process. Use an in-process incumbent duel
   for cross-run comparisons when clock drift exceeds the A/A noise.
8. Profile only when it answers a concrete question; save raw evidence and the
   tool version. A profiling failure is recorded, not treated as a kernel
   failure.
9. Record `candidates.jsonl` (source hash, build command, binary hash,
   environment, runs, decision, reason) and `benchmark.csv`.
10. Keep / Revise / Reject the candidate. Wiki write-back is a separate,
    reviewed step.

## Hard Rules

- Correctness failure never promotes a candidate.
- A performance claim requires comparable source, build, binary, environment
  and workload.
- Never widen the A/A threshold after seeing a candidate; a measured A/A
  above the declared threshold invalidates the run.
- Never compare a ratio across XCORE clock classes (idle/intermediate/boost).
- A direct `bash scripts/...` run is development only; formal evidence comes
  from the `task.yaml` KDA stage commands.
- Never fabricate profiler evidence; missing tools return
  `manual_required` / `unavailable` / `failed`.
- Do not attribute a failure to hardware before the reference and harness have
  passed their own self-checks.
- Keep task-specific source, data and results inside the task workspace.
