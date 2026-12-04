# Prompt Templates

This directory stores the MetaX task prompt. The template is
task-agnostic: fill in the Task Contract before starting an agent session in a
separate task workspace.

## Available Templates

| Path | Purpose |
|---|---|
| `basic-flow.md` | MetaX task prompt: contract, environment probe, draft → plan, implementation, correctness, benchmark, profiling and evidence. |

## How To Use

1. Create or enter the task workspace outside this repository.
2. Copy the template into the agent session.
3. Fill in the Task Contract placeholders, including the exact build,
   validate and benchmark commands.
4. Ask the agent to read the workspace, query `skills/MetaX-KernelWiki`, and
   probe the environment before changing code.
5. Require `docs/draft.md` before implementation and `docs/plan.md` before
   timing.
6. Run the loop with correctness before benchmark, and record every decision.

Task-specific prompts, datasets, acceptance tables and results belong to the
task workspace, not to this repository.
