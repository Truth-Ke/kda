# Agent Instructions — KDA MetaX

This repository is the MetaX adaptation of Kernel Design Agents. It is the
single KDA fork for MetaX MACA work: workflow, platform backend, evidence and
promotion. It is not a generic NVIDIA workflow any more.

## Repository Layers

- `scripts/`, `prompts/`, `docs/` — the operator agent. Everything a single
  operator task needs: stage runner, benchmark checks, diagnosis, experiment
  ledger, task packages and prompts.
- `platforms/` — the MetaX platform adapter: environment/device/clock/profiling
  facts, platform docs and probe evidence. The operator core imports it via
  `get_backend`; it knows nothing about tasks or campaigns.
- `rsi/` — the RSI self-improvement harness (campaign manifest/freeze,
  selection, lineage, duels, paired statistics, determinism sampling, evidence
  checks). It depends on the operator core; the core never imports `rsi/`.
  Run it with `python3 -m rsi.kda_rsi ...`; see `rsi/README.md`.
- `tests/` — operator-core tests; `platforms/tests/` — adapter tests;
  `rsi/tests/` — harness tests.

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
- A task workspace is a clean input context: do not read the parent task
  repository, its git history, pre-RSI archives or evaluation tooling. Start
  from `prompts/task-workspace.md` and the Wiki, not from previous task code.
- Do not create a second adapter repository, a second workflow, a second
  knowledge base, a plugin registry or a Candidate database.
- Commit in two segments: `core:` for operator functionality, then `rsi:` for
  the harness, its tests and records. Fold structural moves into the functional
  commit that needs them; see `CONTRIBUTING.md` for the file boundary.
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

1. Create the external task workspace from `prompts/task-workspace.md`; active workspaces live under the sibling `metax-tasks/` directory.
2. Read the task workspace, then query `skills/MetaX-KernelWiki` through its
   own scripts (`query.py`, `get_page.py`, `get_code.py`); do not copy Wiki
   content into the task or this repository. Templates are optional references;
   if one matches, record its id in `docs/draft.md`.
   Read `platforms/docs/metax-platform.md` before writing the build script; it has the
   validated build/link line, device visibility and timer facts.
3. Fill in the Task Contract (`task.yaml`, `docs/draft.md`, `docs/plan.md`)
   with target/device visibility, kernel, baseline class, correctness
   tolerance basis, benchmark method, commands, evidence paths and acceptance.
4. `python3 scripts/kda.py probe --platform metax --output runs/<id>/environment.json`.
5. After exploration, write `docs/draft.md` and the executable `docs/plan.md`
   before the first formal benchmark.
6. Implement one formal candidate identity at a time; a candidate may contain
   multiple shape-dispatched kernels. Write `runs/<id>/candidate.txt`, run
   build and correctness before timing, and keep the run-scoped source/binary
   hashes, `manifest.json` and measured `runner` consistent across correctness
   and benchmark. Formal runs go through the task.yaml KDA commands; a direct
   stage invocation is development.
7. Record evidence under `runs/<id>/` (candidate, environment, stage logs and
   their `attempts.jsonl`, build hashes/manifest/runner, correctness,
   benchmark, profile) and update `benchmark.csv` / `candidates.jsonl`.
8. Keep/Revise/Reject with a reason. Wiki write-back is a separate, reviewed
   step.

Campaign work (freeze, preflight, selection, duels, paired statistics,
determinism sampling, campaign evidence) is RSI-harness work and is documented
in `rsi/README.md`; it is not part of the per-task workflow above.

## Commands

```bash
python3 scripts/kda.py probe   --platform metax --device <n> --output runs/<id>/environment.json
python3 scripts/kda.py clock   --platform metax --device <n> --output runs/<id>/clock.json
python3 scripts/kda.py clock   --platform metax --device <n> \
  --wait-for READY --release GO --output runs/<id>/clock.json
python3 scripts/kda.py run     --platform metax --stage build|validate|benchmark \
  --device <n> --log-dir runs/<id>/<stage> \
  --expect-json runs/<id>/<artifact>.json [--evaluator-file PATH] -- <command...>
# benchmark: --log-dir runs/<id>/benchmark_log, --check-benchmark,
# and --window-floor-ms <frozen floor>
python3 scripts/kda.py check-benchmark --benchmark runs/<id>/benchmark.json \
  --window-floor-ms <floor> [--device <n>]
python3 scripts/kda.py profile --platform metax --tool mctracer|mcprofiler \
  --output-dir runs/<id>/profile -- <command...>
python3 -m pytest -q            # operator core: tests/; RSI: rsi/tests/
```

RSI harness commands (campaigns, evidence, statistics):

```bash
python3 -m rsi.kda_rsi campaign-preflight --campaign MANIFEST \
  --preflight SPEC.json --output PREFLIGHT.json
python3 -m rsi.kda_rsi campaign-freeze --campaign MANIFEST \
  --preflight PREFLIGHT.json --output FREEZE.json   # records dirty state
python3 -m rsi.kda_rsi campaign-evidence --campaign MANIFEST \
  [--collect] --output EVIDENCE_CHECK.json
python3 -m rsi.kda_rsi run --campaign MANIFEST --campaign-role validation \
  --stage build --task-package DIR -- <command...>
```

## Skills

Only the `MetaX-KernelWiki` submodule is a knowledge skill. Install it with the
agent's own mechanism (for Claude Code: symlink `skills/MetaX-KernelWiki` into
`~/.claude/skills/`). Do not load NVIDIA skills as if they described MetaX
hardware; the Wiki may be used as comparative knowledge and must be labeled
NVIDIA-specific when it is.
