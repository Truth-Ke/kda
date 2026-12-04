# KDA MetaX Task Prompt

You are working in a MetaX kernel optimization task workspace. Your job is to
produce the best correct implementation for the task below and record enough
evidence for another engineer to reproduce and judge it.

## Task Contract

- Task name: `<fill in>`
- Objective: `<fill in the user-facing goal>`
- Target: `platform: metax`, chip `<C500|C550>`, `sdk_version: detect`, `compiler_version: detect`
- Kernel: operator `<GEMM|RMSNorm|MoE|...>`, language `<cuda_cpp|mctlass|triton|tilelang>`, dtype `<bf16|fp16|...>`, layouts/workloads `<fill in>`
- Inputs / outputs: `<shapes, dtypes, layouts, strides, alignment, alias rules>`
- Correctness requirements: `<reference, comparison, tolerance, error behavior>`
- Performance or quality target: `<metric and freeze point, if any>`
- Commands:
  - build: `<exact build command>`
  - validate: `<exact correctness command>`
  - benchmark: `<exact benchmark command>`
  - diagnose: `<optional>`
- Promotion criteria: `<what must be true before a candidate is accepted>`

## Workflow

1. Read the task workspace, existing implementation, tests and this contract.
2. Query the MetaX knowledge base through `skills/MetaX-KernelWiki` (its own
   scripts); do not copy Wiki content into the task.
3. Probe the environment:
   `python3 <kda>/scripts/kda.py probe --platform metax --output runs/<id>/environment.json`.
4. Write `docs/draft.md`: baseline and validation path, risks and unknowns,
   ranked candidate directions, first steps, exact commands, evidence needed.
5. Turn the draft into `docs/plan.md` with frozen semantics, shapes,
   tolerances, measurement method and gates.
6. Implement one candidate at a time. Run the build and the full correctness
   matrix through `scripts/kda.py run`; declare each promised evidence file
   with `--expect-json`/`--artifact` so a missing or malformed artifact fails
   the stage. Do not time a candidate before it passes correctness.
7. Benchmark with device-side timing, warmup to stability, multiple windows and
   A/A noise. Record raw samples, medians and variation.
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
- Never fabricate profiler evidence; missing tools return
  `manual_required` / `unavailable` / `failed`.
- Do not attribute a failure to hardware before the reference and harness have
  passed their own self-checks.
- Keep task-specific source, data and results inside the task workspace.
