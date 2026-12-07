# Prompt Templates

This directory stores the MetaX task prompt and the task workspace contract.
Both are task-agnostic: fill in the Task Contract before starting an agent
session in a separate task workspace.

## Available Templates

| Path | Purpose |
|---|---|
| `basic-flow.md` | MetaX task prompt: contract, environment probe, draft → plan, implementation, correctness, benchmark, profiling and evidence. |
| `task-workspace.md` | Task workspace contract: baseline class, tolerance basis, device provenance, evidence schemas, stage commands and stop conditions. |

## How To Use

1. Create the external task workspace from `task-workspace.md` (tree,
   `task.yaml`, the four scripts and the evidence schemas).
2. Copy `basic-flow.md` into the agent session.
3. Fill in the Task Contract placeholders, including the exact build,
   validate and benchmark commands, `baseline_class`, `tolerance_basis` and
   `device_visibility`.
4. Ask the agent to read the workspace, query `skills/MetaX-KernelWiki`, and
   probe the environment before changing code.
5. Require `docs/draft.md` and `docs/plan.md` before the first formal
   benchmark; exploratory `run_dev*` code may precede them.
6. Run the loop with correctness before benchmark, bind the declared evidence
   with `--expect-json`, and record every decision.

Task-specific prompts, datasets, acceptance tables and results belong to the
task workspace, not to this repository.
