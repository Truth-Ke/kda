# Agent Instructions — KDA MetaX

This repository is the MetaX adaptation of Kernel Design Agents. It is the
single KDA fork for MetaX MACA work: workflow, platform backend, evidence and
promotion. It is not a generic NVIDIA workflow any more.

## Repository Rules

- MetaX only. Do not add NVIDIA GPU targets, Nsight/NCU workflows, NVIDIA
  KernelWiki content, CuTe/`nvidia-cutlass-dsl` assumptions or CUDA Toolkit
  installation paths.
- Keep "CUDA-compatible" only where the MetaX environment actually supports it:
  `.cu` sources, `cucc`, and the CUDA-API-to-MACA compatibility boundary.
- Use English for repository-facing files, comments, documentation, prompts and
  commit messages.
- Task workspaces live outside this repository, as in upstream KDA. Keep their
  generated runs, builds and profile artifacts out of this repository; the
  workflow, backend, CLI and evidence rules stay in the repository core.
- Do not create a second adapter repository, a second workflow, a second
  knowledge base, a plugin registry or a Candidate database.
- Generated outputs go to `runs/`, `outputs/`, `profile/`; these are ignored
  by git.
- Code style: small deep modules with documented interfaces; no speculative
  abstractions; no "just in case" parameters. Every new module must earn its
  interface.

## Hard Rules

1. Correctness failure never promotes a candidate.
2. A benchmark is only comparable when the same source hash, build command and
   environment were used; otherwise say so.
3. Profiling failure is not kernel failure. Record it and continue.
4. Never fabricate profiler evidence: missing or version-specific tools return
   `manual_required` / `unavailable` / `failed`.
5. Never overwrite `PATH`, `LD_LIBRARY_PATH`, `MACA_PATH`, `CUCC_PATH` or
   `CUDA_PATH`; merge them and preserve the originals.
6. Do not attribute a failure to hardware before the reference and harness have
   passed their own self-checks.

## Expected Agent Workflow

1. Create or enter an external task workspace; the sample workspaces for this checkout live in the sibling `metax-tasks/` directory.
2. Read the task workspace, then query `skills/MetaX-KernelWiki` through its
   own scripts (`query.py`, `get_page.py`, `get_code.py`); do not copy Wiki
   content into the task or this repository.
3. Fill in the Task Contract (`docs/plan.md` and, when helpful, a `task.yaml`)
   with target, kernel, commands and acceptance.
4. `python3 scripts/kda.py probe --platform metax --output runs/<id>/environment.json`.
5. Write `docs/draft.md`, then the executable `docs/plan.md`.
6. Implement one candidate at a time; run build and correctness before timing.
7. Record evidence under `runs/<id>/` (environment, command, logs, correctness,
   benchmark, profile) and update `benchmark.csv` / `candidates.jsonl`.
8. Keep/Revise/Reject with a reason. Wiki write-back is a separate, reviewed
   step.

## Commands

```bash
python3 scripts/kda.py probe   --platform metax --output runs/<id>/environment.json
python3 scripts/kda.py run     --platform metax --stage build|validate|benchmark \
  --log-dir runs/<id>/<stage> --expect-json runs/<id>/<artifact>.json \
  -- <command...>
python3 scripts/kda.py profile --platform metax --tool mctracer|mcprofiler \
  --output-dir runs/<id>/profile -- <command...>
python3 -m unittest discover -s tests
```

## Skills

Only the `MetaX-KernelWiki` submodule is a knowledge skill. Install it with the
agent's own mechanism (for Claude Code: symlink `skills/MetaX-KernelWiki` into
`~/.claude/skills/`). Do not load NVIDIA skills as if they described MetaX
hardware; the Wiki may be used as comparative knowledge and must be labeled
NVIDIA-specific when it is.
