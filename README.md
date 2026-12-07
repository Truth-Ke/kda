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
| Operator core (`scripts/`, `prompts/`) | Task Contract, draft → plan, implementation loop, stages, evidence, Candidate Keep/Revise/Reject |
| MetaX platform adapter (`platforms/`) | Device/SDK/tool identification, environment merge, clock, profiling dispatch; platform docs and evidence. Not part of the KDA workflow; imported by the core. |
| RSI harness (`rsi/`) | Campaign manifest/freeze, selection, lineage, duels, paired statistics, determinism sampling, campaign evidence. Depends on the operator core; the core never imports `rsi/`. |
| Knowledge source | [MetaX-KernelWiki](https://github.com/Truth-Ke/MetaX-KernelWiki) as a pinned Git submodule at `skills/MetaX-KernelWiki` |

Task workspaces live outside this repository, as in upstream KDA. The companion
sample workspaces for this checkout live in the sibling `metax-tasks/`
directory; their runs, builds and profile artifacts never enter this
repository. KDA does not embed a second workflow, a second knowledge base or a
plugin framework. Commit history has two segments, `core:` then `rsi:`; see
[CONTRIBUTING.md](CONTRIBUTING.md).

## Quick start

```bash
# 1. Initialize the knowledge submodule
git submodule update --init --recursive

# 2. Make the Wiki skill discoverable by Claude Code (optional but recommended)
mkdir -p ~/.claude/skills
ln -s "$(pwd)/skills/MetaX-KernelWiki" ~/.claude/skills/MetaX-KernelWiki

# 3. Identify the environment
python3 scripts/kda.py probe --platform metax --output runs/run_001/environment.json
python3 scripts/kda.py clock --platform metax --output runs/run_001/clock.json

# 4. Execute Task Contract stages (exact commands come from the task)
python3 scripts/kda.py run --platform metax --stage build --device 4 \
  --log-dir runs/run_001/build -- bash -c 'make clean && make'
python3 scripts/kda.py run --platform metax --stage validate --device 4 \
  --log-dir runs/run_001/validate \
  --expect-json runs/run_001/correctness.json \
  -- <task validate command>
python3 scripts/kda.py run --platform metax --stage benchmark --device 4 \
  --log-dir runs/run_001/benchmark_log \
  --expect-json runs/run_001/benchmark.json --check-benchmark \
  --window-floor-ms 2.0 -- <task benchmark command>

# 5. Collect profiling evidence when needed
python3 scripts/kda.py profile --platform metax --tool mctracer \
  --output-dir runs/run_001/profile -- bash benchmark.sh
```

Exit codes: `0` success, `2` usage, `3` environment/problem, an unresolved
pinned device, or profiling unavailable; `4` profiling tool failure; `5` a
declared evidence artifact is missing, stale, not valid JSON, or fails the
benchmark evidence contract; `run` returns the executed command's exit code
unchanged (a failing command wins over an evidence failure).

`clock --wait-for READY --release GO` is the warm-state handshake: it blocks
until the runner touches READY, samples, then touches GO; the runner keeps the
measured workload running while it spins on GO. Both markers must be fresh:
the stage script records the removal epoch and passes `--fresh-after EPOCH`,
so only a marker older than that cutoff is refused; a READY touched by the
current runner during sampler startup is accepted. Without the cutoff, any
pre-existing marker is refused.

Each `kda.py run` is one attempt. The latest attempt stays at the stage log
directory root; a retry moves the previous attempt's KDA files to
`attempts/attempt_NNN/`, copies its declared `--expect-json` files under
`declared/`, and appends one summary line per attempt to `attempts.jsonl`.
The latest attempt remains the predecessor-evidence source for the next
stage. Each ledger line also records provenance: `agent_commit`/`agent_dirty`,
`prompt_sha256`, `tool_sha256`, `evaluator_sha256` (plus any
`--evaluator-file PATH` a task declares for its reference/timer) and the probe
environment snapshot's hash and compact fields. The benchmark check requires
both per-arm calibration minima (`burst_candidate_min`,
`burst_baseline_min`) and, with `--device N`, binds the recorded
`device.visibility` to N. `--window-floor-ms F` enforces a frozen floor above
the schema 0.2 ms on the raw `window_ms`/`baseline_window_ms` arrays, which
are then required.

## Repository layout

```text
kda/
├── README.md
├── CLAUDE.md
├── LICENSE                  # upstream mixed license, retained
├── CONTRIBUTING.md
├── .gitmodules              # MetaX-KernelWiki only
├── docs/                    # operator-core docs
│   └── agent-flow.md        # the MetaX task loop and hard constraints
├── prompts/                 # operator-core prompts and checklists
├── scripts/                 # operator core (single-task workflow)
│   ├── kda.py               # CLI: probe / clock / run / checks / profile
│   ├── attempt_log.py       # attempt-scoped stage evidence and ledger
│   ├── benchmark_evidence.py # benchmark.json contract checks
│   ├── build_guard.py       # build identity guard
│   ├── build_determinism.py # toolchain determinism probe (consumed by the guard)
│   ├── command_runner.py    # command execution + evidence logging
│   ├── duel_evidence.py     # duel.json checks
│   ├── experiment_ledger.py # diagnosis → experiment → outcome ledger
│   ├── profile_diagnosis.py # checked profiler diagnosis
│   ├── provenance.py        # agent/prompt/tool/evaluator provenance hashes
│   ├── run_hooks.py         # optional integration interface for `run`
│   ├── runtime_env.py       # device/clock/marker/JSON/hash helpers
│   ├── stage_runner.py      # one entry for build/validate/benchmark/duel
│   └── task_package.py      # read-only task package / workspace allowlist
├── platforms/               # MetaX platform adapter (not per-task KDA logic)
│   ├── README.md            # boundary and layout
│   ├── __init__.py          # get_backend factory
│   ├── base.py              # PlatformBackend Protocol and value types
│   ├── metax.py             # MetaX implementation
│   ├── docs/metax-platform.md # platform facts and build/benchmark rules
│   ├── evidence/c500-api-surface/ # raw probe evidence
│   └── tests/               # adapter tests
├── rsi/                     # RSI self-improvement harness (not per-task)
│   ├── README.md            # boundary, usage, evidence
│   ├── kda_rsi.py           # CLI: campaign-* / build-determinism / paired-stats / ...
│   ├── campaign.py          # campaign manifest, split, freeze, selection, lineage
│   ├── campaign_evidence.py # live campaign directory self-check
│   ├── run_campaign.py      # campaign hooks for `kda.py run`
│   ├── paired_stats.py      # A/A-adjusted paired log-speedup CI
│   ├── docs/                # rsi-v*.md cycle records
│   ├── evidence/            # per-cycle evidence
│   └── tests/               # harness tests
├── skills/
│   └── MetaX-KernelWiki/    # pinned submodule, the only knowledge source
└── tests/                   # operator-core tests
```

## Task Contract

Create each workspace from `prompts/task-workspace.md`; the contract below is
the minimum the template fills in.

```yaml
task:
  name: mctlass-gemm-single-card
  objective: reproduce and evaluate a MetaX GEMM implementation

target:
  platform: metax
  chip: C500
  device_visibility: "CUDA_VISIBLE_DEVICES=4"
  sdk_version: detect
  compiler_version: detect

kernel:
  operator: GEMM
  language: mctlass
  dtype: bf16
  layouts: []
  workloads: []

baseline:
  class: simt-reference  # or library-baseline / tuned-library
  source: "<path or description>"
  command: "<exact baseline command>"

correctness:
  tolerance_basis: "<dtype, accumulation, observed distribution; frozen before timing>"
  tolerances: {atol: "<value>", rtol: "<value>"}
  negatives: []
  invariants: []

kda_path: /mnt2/kezengxiang/inference/kerenl/kda
commands:
  build: >-
    python3 "$KDA/scripts/kda.py" run --platform metax --stage build
    --log-dir runs/$RUN_ID/build --timeout 1800
    --expect-json runs/$RUN_ID/build/manifest.json
    --artifact runs/$RUN_ID/build/source.sha256
    --artifact runs/$RUN_ID/build/binary.sha256
    --artifact runs/$RUN_ID/build/runner
    -- bash scripts/build.sh $RUN_ID
  validate: >-
    python3 "$KDA/scripts/kda.py" run --platform metax --stage validate
    --log-dir runs/$RUN_ID/validate
    --expect-json runs/$RUN_ID/correctness.json
    -- bash scripts/validate.sh $RUN_ID
  benchmark: >-
    python3 "$KDA/scripts/kda.py" run --platform metax --stage benchmark
    --log-dir runs/$RUN_ID/benchmark_log
    --expect-json runs/$RUN_ID/benchmark.json --check-benchmark
    -- bash scripts/benchmark.sh $RUN_ID
  diagnose: "<optional diagnostic command>"

evidence:
  candidate: runs/$RUN_ID/candidate.txt
  build_hashes: runs/$RUN_ID/build/{source.sha256,binary.sha256,manifest.json,runner}
  correctness: runs/$RUN_ID/correctness.json
  benchmark: runs/$RUN_ID/benchmark.json
  candidates: candidates.jsonl
  benchmark_csv: benchmark.csv

acceptance:
  correctness: required
  benchmark: required
  performance_target: "<optional measurable target>"
  regression_policy: "<task-specific policy>"

stop_conditions:
  time_budget_min: 90
  blocker_min: 15
```

The backend fills `sdk_version` and `compiler_version` via `probe`; the task
owns the three commands. See `docs/agent-flow.md` for the loop,
`platforms/docs/metax-platform.md` for platform rules and `prompts/basic-flow.md` for the
agent entry prompt; `prompts/task-workspace.md` has the workspace contract and
the evidence schemas.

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
