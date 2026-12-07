# RSI harness

This directory is the self-improvement (RSI) evaluation harness. It is not
part of the operator agent's per-task workflow.

## Boundary

| Layer | Owns | Does not own |
| --- | --- | --- |
| Operator core (`scripts/`, `prompts/`, `docs/`) | One task: contract, stages, build/validate/benchmark/diagnose, run provenance, build guard, task package, experiment ledger | Campaigns, freeze, selection, lineage, duels, paired statistics, determinism sampling |
| RSI harness (`rsi/`) | Campaign manifest/freeze, split/selection, lineage, duel pairs, paired statistics, toolchain determinism sampling, live campaign evidence | Kernel implementation, stage execution, per-run evidence |

Dependency rule: `rsi/` may import the operator core; the operator core never
imports `rsi/`. The only seam is `scripts/run_hooks.py`, an optional interface
that the RSI CLI passes to `kda.py run`. The operator CLI works without it.

## Layout

```
rsi/
  kda_rsi.py           # CLI: python3 -m rsi.kda_rsi <command>
  campaign.py          # manifest, split, freeze, selection, lineage, test decision
  campaign_evidence.py # live directory self-check (stage log, ledgers, freeze records)
  paired_stats.py      # A/A-adjusted paired log-speedup CI
  run_campaign.py      # campaign hooks for the operator `run`
  docs/                # rsi-v8..v24 cycle records and reviews
  evidence/            # per-cycle evidence collected from the campaigns
  tests/               # harness tests
```

## Usage

```bash
python3 -m rsi.kda_rsi --help

# Campaign lifecycle
python3 -m rsi.kda_rsi campaign-preflight --campaign MANIFEST --preflight SPEC.json --output PREFLIGHT.json
python3 -m rsi.kda_rsi campaign-freeze    --campaign MANIFEST --preflight PREFLIGHT.json --output FREEZE.json
python3 -m rsi.kda_rsi campaign-check     --campaign MANIFEST --role validation --json runs/<id>/benchmark.json
python3 -m rsi.kda_rsi campaign-freeze-check --campaign MANIFEST --freeze FREEZE.json
python3 -m rsi.kda_rsi campaign-lineage   --campaign MANIFEST --evidence LINEAGE.json
python3 -m rsi.kda_rsi campaign-evidence  --campaign MANIFEST --collect
python3 -m rsi.kda_rsi campaign-log       --kind issue|decision|experience --ledger FILE --record JSON

# Stage execution with the campaign context
python3 -m rsi.kda_rsi run --campaign MANIFEST --campaign-role validation \
  --stage build --task-package DIR --run-id run_001 --formal \
  --log-dir runs/run_001/build --expect-json runs/run_001/build/manifest.json \
  --artifact runs/run_001/build/binary.sha256 -- bash scripts/build.sh run_001

# Toolchain determinism, paired statistics, experiment checks
python3 -m rsi.kda_rsi build-determinism --manifest ... --build-dir ... --output RECORD.json -- <build command>
python3 -m rsi.kda_rsi paired-stats --benchmark BENCH.json --family NAME --mde-pct 3.0
python3 -m rsi.kda_rsi check-experiments --experiments experiments.jsonl
```

## Entry point

New campaigns run through `python3 -m rsi.kda_rsi ...`. Historical campaign
evidence keeps its recorded command strings.

## Evidence repository

Campaign evidence (manifests, freeze records, ledgers, observations, issue
logs) lives outside this repository in the sibling `metax-eval/` repository,
under `round-cont-opt/`. This directory keeps the harness code, cycle
documents and the evidence snapshots that belong to the harness itself.