# RSI v10 — `KDA_ROOT` in the stage environment

Status: implemented on branch `rsi/v10` from `rsi/v9` at `fef374d`; code and
docs commit `f915b7c`. 133 unit tests pass. C500 stage evidence and one full
task validation (softmax-masked-fp32, GPU 1) pass. The change is one stage
environment variable; no benchmark gate, tolerance or evidence schema changed.

## Inputs

- Four-task A/B: `metax-eval/round-kda-v8-ab/REPORT.md` and
  `WIKI_ISSUES.md`; the eight arm `KDA_ISSUES.md` files.
- v9 pilot and v10 task issue records, especially cumprod v9 item 7
  ("Missing KDA root in the stage environment") and the v9 pilot's
  `benchmark.sh` fallback `KDA=${KDA:-/tmp/kda-v9-ab}`.
- `scripts/kda.py`, `scripts/command_runner.py`, the task workspace prompt and
  `docs/agent-flow.md`.

## Problem

`_stage_env` exported `KDA_STAGE`, `KDA_LOG_DIR`, `KDA_PLATFORM` and, when
pinned, `KDA_DEVICE`. It did not export the checkout root. A stage script that
needs a second KDA call, notably the separate-process clock handshake, had to
hard-code the checkout path. The task.yaml commands use `$KDA` for the outer
Python invocation, but that variable is not part of the child stage
environment. With a frozen evaluator, re-pointing a workspace at another KDA
checkout required editing and re-freezing the stage script.

## Change

`scripts/kda.py` now sets `KDA_ROOT` in `_stage_env` for every stage,
including development invocations:

```python
env["KDA_ROOT"] = str(KDA_ROOT)
```

The value is the absolute checkout that launched the stage
(`Path(__file__).resolve().parents[1]`). It overrides an inherited
`KDA_ROOT`, so a stale ambient value cannot silently direct the stage script
to another checkout. The docstring, `prompts/task-workspace.md` and
`docs/agent-flow.md` document the variable and the callback form
`python3 "$KDA_ROOT/scripts/kda.py" ...`.

Tests (`tests/test_metax_backend.py`, `RunEvidenceTest`):

- the stage environment injection test now also checks `KDA_ROOT`;
- a new test sets an inherited `KDA_ROOT=/stale/kda` and checks the child
  sees the launcher root, not the stale value.

`python3 -m unittest discover -s tests`: 133 tests, OK.

## C500 evidence

The evidence was generated after commit `f915b7c` from the clean worktree, so
the attempt ledger names the commit and `agent_dirty=false`. Command:

```bash
python3 scripts/kda.py run --platform metax --stage validate --device 0 \
  --log-dir docs/evidence/rsi-v10/stage_env_log --timeout 60 -- \
  bash -c 'printf "KDA_ROOT=%s\nKDA_STAGE=%s\nKDA_LOG_DIR=%s\nKDA_PLATFORM=%s\nKDA_DEVICE=%s\n" \
    "$KDA_ROOT" "$KDA_STAGE" "$KDA_LOG_DIR" "$KDA_PLATFORM" "$KDA_DEVICE" \
    > docs/evidence/rsi-v10/stage_env.txt; \
    python3 "$KDA_ROOT/scripts/kda.py" clock --help \
    > docs/evidence/rsi-v10/clock_help.txt'
```

The child printed:

```text
KDA_ROOT=/tmp/kda-v10
KDA_STAGE=validate
KDA_LOG_DIR=/tmp/kda-v10/docs/evidence/rsi-v10/stage_env_log
KDA_PLATFORM=metax
KDA_DEVICE=0
```

`clock --help` resolved through `"$KDA_ROOT/scripts/kda.py"` and exited 0.
The attempt ledger records `agent_commit=f915b7ca91ee…`, `agent_dirty=false`,
the tool/evaluator hashes and the stage identity. Files:
`docs/evidence/rsi-v10/stage_env.txt`, `clock_help.txt`,
`stage_env_log/{command.json,attempts.jsonl,stdout.log,stderr.log}`.

The first pre-commit trial used `"$KDA_ROOT/scripts/kda.py"` directly and
exited 126 because the script is not executable (the task commands use
`python3`). The evidence above is a fresh run after the commit; the failed
trial was removed with the pre-commit directory, not cited.

## One-task validation

Workspace: `metax-tasks/rsi-v10/softmax-masked-fp32`; task definition copied
from the A/B v9 softmax task, with `kda_path: /tmp/kda-v10` (task.yaml sha256
`8afe0ac0…4e1c`, unchanged through the run). Fresh Claude sub-agent, GPU 1,
90-minute budget; the brief required every stage-script KDA callback to use
the injected `KDA_ROOT`.

- Formal run `run_001`: build 5.0 s, validate 31.9 s, benchmark 17.1 s; all
  exit 0, one attempt each.
- Correctness: pass on 13/13 cases (5 task workloads plus 8 edge shapes);
  three negatives rejected; invariants pass; frozen atol/rtol 1e-5.
- Benchmark: 8 ABBA groups, 3.0% A/A, 2.5 ms burst target, 2.0 ms floor.
  Main 3.098x (A/A 0.070%); guards 3.962x/1.243x/3.821x/2.166x; raw windows
  >= 2.511 ms; XCORE 1125/1125 MHz every workload.
- `--check-benchmark --window-floor-ms 2.0 --device 1`: pass, no problems;
  `ab_guard.sh verify`: four files; run-scoped probe identical to `run_000`.
- `KDA_ROOT` evidence: benchmark stage stdout contains
  `KDA_ROOT=/tmp/kda-v10`; `scripts/benchmark.sh` lines 20-23 hard-require
  `KDA_ROOT`, lines 122/131 run the clock handshake through
  `"$KDA_ROOT/scripts/kda.py"`, line 261 runs the task-side
  `check-benchmark`. `grep -R "kda-v10\|/tmp/kda" scripts/` returns no
  matches. The five-workload `--fresh-after` handshake completed without a
  stale rejection.
- Provenance: attempt ledgers name `f915b7c`, `agent_dirty=false`, and the
  evaluator hash; the workspace's task.yaml hash matches the pre-run value.
- Session: 1,399,491 ms harness duration (23.3 min), 220,374 sub-agent
  tokens; the agent reports 19.2 min probe-to-formal and ~25 min total.

The validation also produced three Wiki findings (no row/masked softmax
contract, non-self-contained wave-reduction helper, undocumented
`grep_wiki.py` regex dialect). They are appended to
`metax-eval/round-kda-v8-ab/WIKI_ISSUES.md`; the Wiki was not modified.

## Residual and boundaries

- `KDA_ROOT` is a path, not a checkout-integrity proof. The stage script still
  records its own source/binary hashes and the wrapper's provenance names the
  commit; a moved or replaced checkout fails visibly rather than silently.
- `KDA_ROOT` is KDA-owned and is overridden in the child; the task-level
  `$KDA` variable remains the outer-command spelling in `task.yaml`.
- No gate, tolerance, floor, clock rule or evidence schema changed. No Wiki
  file, round-10 workspace or main-worktree prompt hunk was touched.
- Not selected this round: stage-script deletion of the wrapper log
  directory, duplicated window floor, workload-coupled handshake, A/A pairing
  notes. They remain in the KDA issue records for a later round.
