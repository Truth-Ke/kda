# Agent Flow — MetaX Kernel Work

KDA MetaX is a repeatable loop for agent-driven MetaX MACA kernel work: explore
the task and the knowledge base, implement, validate, measure, decide and
record. The loop is guidance, not a mechanical state machine; the three hard
constraints below always apply.

## Hard Constraints

1. **Correctness first.** A candidate that fails its correctness matrix never
   promotes.
2. **Comparable benchmark only.** A performance claim requires the same source,
   build command, binary, environment and workload; otherwise it is reported as
   not comparable.
3. **Evidence before knowledge.** Nothing becomes "verified knowledge" without
   recorded evidence. Wiki write-back is a separate, reviewed step.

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
several directions in parallel or specialize by shape. Only the three hard
constraints are fixed.

## Task Contract

Each task workspace states:

- `task`: name and objective.
- `target`: `platform: metax`, `chip`, `sdk_version: detect`,
  `compiler_version: detect`.
- `kernel`: operator, language (`cuda_cpp`, `mctlass`, `triton`, `tilelang`),
  dtype, layouts, workloads.
- `commands`: exact build, validate, benchmark and optional diagnose commands.
- `acceptance`: correctness requirement, benchmark requirement, optional
  performance target, regression policy.

`platform` and `language` are independent dimensions: the same MetaX backend
runs mcTlass, mcTriton or TileLang tasks; their build commands come from the
task, not from a new backend.

## Draft and Plan

- `docs/draft.md`: baseline state, validation path, risks/unknowns, ranked
  candidate directions, first steps, exact commands, evidence required to
  promote/revise/reject.
- `docs/plan.md`: the executable plan with frozen semantics, shapes,
  tolerances, measurement method, gates and thresholds.

Do not edit operator code before the draft exists; do not freeze thresholds
after seeing candidate data.

## Evidence and Failure Classification

Every run writes into `runs/<run_id>/`:

```text
runs/<run_id>/
├── environment.json     # from scripts/kda.py probe
├── command.json         # per stage, written by command_runner
├── artifacts.json       # per stage, when --artifact/--expect-json is used
├── stdout.log           # per stage
├── stderr.log           # per stage
├── correctness.json     # task-produced, full-output comparison
├── benchmark.json       # task-produced, with raw samples
└── profile/
    ├── raw/             # tool raw output
    ├── profile.log
    ├── profile.json     # status / returncode / message
    └── summary.md
```

`kda.py run --expect-json <path>` parses a declared JSON artifact and records
its sha256/size in the stage's `artifacts.json`; a missing or malformed file
fails the stage with exit 5. `--artifact <path>` records any produced file
(binary, log, build manifest) the same way. Relative paths resolve against
`--cwd`. Declare the evidence the task contract promises; do not rely on the
command's exit code alone.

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
