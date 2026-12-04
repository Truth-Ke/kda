# KDA MetaX

Kernel Design Agents for MetaX MACA GPUs. This repository is a direct fork of
[NVlabs/kda](https://github.com/NVlabs/kda) at
`acdd79343c5e9d0c7cb96289f26fd3f1051ce785`, adapted in place into a MetaX
kernel optimization workflow. NVIDIA-only skills, export tooling and hardware
targets have been removed; the shared workflow, evidence rules and promotion
decisions remain.

## What this repository owns

| Component | Responsibility |
| --- | --- |
| KDA workflow | Task Contract, draft → plan, implementation loop, evidence, Candidate Keep/Revise/Reject |
| Platform backend | Device/SDK/tool identification, safe environment preparation, profiling dispatch (`scripts/platforms/`) |
| Knowledge source | [MetaX-KernelWiki](https://github.com/Truth-Ke/MetaX-KernelWiki) as a pinned Git submodule at `skills/MetaX-KernelWiki` |

Task workspaces live outside this repository, as in upstream KDA. The companion
sample workspaces for this checkout live in the sibling `metax-tasks/`
directory; their runs, builds and profile artifacts never enter this
repository. KDA does not embed a second workflow, a second knowledge base or a
plugin framework.

## Quick start

```bash
# 1. Initialize the knowledge submodule
git submodule update --init --recursive

# 2. Make the Wiki skill discoverable by Claude Code (optional but recommended)
mkdir -p ~/.claude/skills
ln -s "$(pwd)/skills/MetaX-KernelWiki" ~/.claude/skills/MetaX-KernelWiki

# 3. Identify the environment
python3 scripts/kda.py probe --platform metax --output runs/run_001/environment.json

# 4. Execute Task Contract stages (exact commands come from the task)
python3 scripts/kda.py run --platform metax --stage build \
  --log-dir runs/run_001/build -- bash -c 'make clean && make'
python3 scripts/kda.py run --platform metax --stage validate \
  --log-dir runs/run_001/validate \
  --expect-json runs/run_001/correctness.json \
  -- <task validate command>
python3 scripts/kda.py run --platform metax --stage benchmark \
  --log-dir runs/run_001/benchmark \
  --expect-json runs/run_001/benchmark.json \
  -- <task benchmark command>

# 5. Collect profiling evidence when needed
python3 scripts/kda.py profile --platform metax --tool mctracer \
  --output-dir runs/run_001/profile -- bash benchmark.sh
```

Exit codes: `0` success, `2` usage, `3` environment/problem or profiling
unavailable, `4` profiling tool failure, `5` a declared evidence artifact is
missing or not valid JSON; `run` returns the executed command's exit code
unchanged (a failing command wins over an evidence failure).

## Repository layout

```text
kda/
├── README.md
├── CLAUDE.md
├── LICENSE                  # upstream mixed license, retained
├── CONTRIBUTING.md
├── .gitmodules              # MetaX-KernelWiki only
├── docs/
│   ├── agent-flow.md        # the MetaX task loop and hard constraints
│   └── metax-platform.md    # environment, backend, build, benchmark, profiling rules
├── prompts/
│   ├── README.md
│   └── basic-flow.md        # MetaX task prompt
├── skills/
│   └── MetaX-KernelWiki/    # pinned submodule, the only knowledge source
├── scripts/
│   ├── kda.py               # CLI: probe / run / profile
│   ├── command_runner.py    # command execution + evidence logging
│   └── platforms/
│       ├── __init__.py      # get_backend factory
│       ├── base.py          # PlatformBackend Protocol + value types
│       └── metax.py         # the only backend implementation
└── tests/
    └── test_metax_backend.py
```

## Task Contract

Each task workspace carries a contract like:

```yaml
task:
  name: mctlass-gemm-single-card
  objective: reproduce and evaluate a MetaX GEMM implementation

target:
  platform: metax
  chip: C500
  sdk_version: detect
  compiler_version: detect

kernel:
  operator: GEMM
  language: mctlass
  dtype: bf16
  layouts: []
  workloads: []

commands:
  build: "<exact build command>"
  validate: "<exact correctness command>"
  benchmark: "<exact benchmark command>"
  diagnose: "<optional diagnostic command>"

acceptance:
  correctness: required
  benchmark: required
  performance_target: "<optional measurable target>"
  regression_policy: "<task-specific policy>"
```

The backend fills `sdk_version` and `compiler_version` via `probe`; the task
owns the three commands. See `docs/agent-flow.md` for the loop,
`docs/metax-platform.md` for platform rules and `prompts/basic-flow.md` for the
agent entry prompt.

## Status and limitations

- The first version supports one platform (`metax`) and the CUDA-compatible
  C/C++ path (`cucc`); mcTlass, mcTriton and TileLang remain task-level
  choices with their own build commands.
- `mcTracer` collection requires a reachable tracer RPC endpoint; when it is
  unavailable the CLI records `failed` and never blocks correctness or
  benchmark evidence.
- `mcProfiler` is reported as `manual_required` unless a version-specific
  collection interface is configured; no metrics are fabricated.
- Sample operator work and its final evidence live in the external
  `metax-tasks/` workspace, not in this repository.

## License and attribution

This fork retains the upstream mixed license (source: Apache-2.0,
documentation/skills: CC-BY-4.0) and the original NVIDIA copyright notices for
inherited code. The `MetaX-KernelWiki` submodule carries its own MIT license.
See [LICENSE](LICENSE) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
