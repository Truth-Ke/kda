# RSI v8 — Attempt evidence, provenance and a floor that cannot be skipped

Status: v8.1/v8.2 implemented and validated on C500 (`8f9c6e2`); v8.3
attempt provenance added after the deep-research report was published
(`c56d836`). Branch `rsi/v8` from `rsi/task-input-v1` at `94456dc` (v7).
This document is the single process record for this RSI iteration; the
deep-research cross-check and the round-10/Wiki boundary are below.

## Inputs read

- KDA: `README.md`, `CLAUDE.md`, `scripts/kda.py`,
  `scripts/benchmark_evidence.py`, `scripts/command_runner.py`,
  `scripts/platforms/{base,metax}.py`, `prompts/task-workspace.md`,
  `prompts/basic-flow.md`, `docs/agent-flow.md`, `docs/metax-platform.md`,
  `tests/`.
- Evaluation: rounds 4–9 `README.md` and `OBSERVATIONS.md`, all four round-8
  `KDA_ISSUES.md`, the round-9 `KDA_ISSUES.md` and `STATUS.md`, and the
  round-9 failed-attempt evidence under `runs/run_001/benchmark_fail1|2/`.
- Deep research: `/tmp/rsi-deep-research.md` was not present at the start;
  it was published during the round (18:46) and read in full. Its findings and
  the v8 agreement/conflict table are in "Deep research report and v8
  cross-check".

## Local evidence

### Retries are routine, and the wrapper overwrites their evidence

`command_runner.run_command` writes `command.json`, `stdout.log` and
`stderr.log` at fixed paths in the stage log directory; `kda.py` writes
`artifacts.json` and `evidence_check.json` at fixed paths too. Every retry of
the same stage writes over the previous attempt. Retries are not an edge case:

| Round | Retry evidence |
|---|---|
| 5 | int8 `guard_h37` measured 4.998% A/A, was re-timed at a 2 ms floor |
| 6 | histogram's first `GROUPS` assignment failed; stage re-run |
| 7 | GEMV `guard_r1` measured 3.62%, re-timed with a doubled burst |
| 8 | scatter `guard_dup` attempted bursts 48 → 96 → 192; attention/conv2d/swiglu all had dev failures |
| 9 | run_001 benchmark rejected twice by the 2% A/A gate; 751.8 s per failed attempt |

Round 9's task manually copied the two failed attempts to
`runs/run_001/benchmark_fail1/` and `benchmark_fail2/` (stdout, stderr and a
411 KB `bench_workloads.json` each). The surviving
`runs/run_001/benchmark_log/` contains only the last failed attempt's
`command.json` (`exit_code: 1`, `duration_s: 751.807`) and
`artifacts.json` recording `benchmark.json` as `"missing"`. The first failed
attempt's KDA-owned records (`command.json`, `artifacts.json`,
`evidence_check.json`) are gone; only the task's hand copies survive. This is
the observation defect: the workflow's most diagnosis-relevant events (why a
stage failed) are exactly the ones overwritten.

### The frozen window floor is still bypassable

Round 8 (4/4 tasks) and round 9 (min window 2.008 ms) show that the task's
frozen window floor (2–4 ms) is the real gate. v7 added
`--window-floor-ms F`, but `_check_windows` only inspects `window_ms` /
`baseline_window_ms` **when those keys exist**. The schema example in
`prompts/task-workspace.md` does not include them, and the checker's
docstring says raw windows are optional ("keep the raw window durations in an
extra `window_ms` array when the structure matters"). A document with 0.3 ms
windows, per-call `samples`, and no raw window arrays passes
`--window-floor-ms 2.0`; that is the exact failure mode the v7 change exists
to prevent.

Real evidence (419 workloads in rounds 8–9) shows the two representations are
consistent: `min(samples) * burst == min(window_ms)` and
`max(samples) * burst == max(window_ms)` in every workload. So requiring raw
windows for a frozen floor does not change any valid round-8/9 document.

## Diagnosis

1. **Observation schema:** a stage attempt is not a recorded unit. The wrapper
   keeps only the latest attempt's command record and never snapshots the
   evidence a failed attempt declared. The task has to invent retry history
   (`benchmark_fail1/2`, a task-side `attempts` field), and the evaluator
   cannot compare a failed attempt to the passing re-run.
2. **Evaluation gate:** the v7 frozen floor is conditional on optional raw
   window arrays, so the machine check is weaker than the task's frozen gate.
   The gate should check the raw windows the task already records, and a
   frozen floor should require them.

Both are the same class of defect: a stage's declared evidence is not bound
strongly enough to the thing it claims to prove (the attempt that produced
it, and the windows the floor applies to).

## Planned changes (one at a time, each reversible)

### v8.1 — attempt-scoped stage evidence

- New `scripts/attempt_log.py`: `open_attempt(log_dir)` archives the previous
  attempt's KDA-owned files into
  `<log_dir>/attempts/attempt_NNN/` and returns the current attempt;
  `append_ledger(log_dir, entry)` appends one compact JSON line to
  `<log_dir>/attempts.jsonl`.
- `_record_artifacts` copies each declared `--expect-json` file into
  `<attempt>/declared/NN_<name>` and records the copy in `artifacts.json`.
- `command.json` records `attempt` and `ended_at`; the `run` summary prints
  `attempt`; the ledger records exit code, duration, timeout, artifact
  validity, benchmark-check problems and declared-JSON hashes.
- The latest attempt stays at the top level, so predecessor evidence checks
  and existing consumers keep working; `attempts/` and `attempts.jsonl` are
  additive.
- Docs: evidence tree and retry guidance in `docs/agent-flow.md`,
  `prompts/task-workspace.md` and `README.md`.
- Tests: retry preserves the failed command and stdout; declared
  `benchmark.json` snapshots survive an overwrite; the ledger records both
  attempts; a fresh stage writes attempt 1.

### v8.2 — the frozen floor checks raw windows

- When `window_floor_ms > WINDOW_FLOOR_MS` (a task froze a stricter floor),
  both `window_ms` and `baseline_window_ms` are required for every workload;
  the floor is checked on their minima. The schema floor (0.2 ms) keeps the
  current optional behavior.
- Docs: the benchmark JSON example includes the raw arrays; the template
  states that `--window-floor-ms` requires them.
- Tests: frozen floor without raw windows fails with a precise problem; with
  raw windows it passes/fails on the raw minimum; a per-call `samples` array
  cannot substitute; the schema floor stays backward compatible.

### v8.3 — attempt provenance

The deep-research report's P0 observation-schema item asks every attempt to
record the agent, prompt, tool and evaluator versions, bound to the existing
environment/source/binary/correctness/benchmark/clock/A-A evidence. v8.3 adds
`scripts/provenance.py` and a `provenance` block to every `attempts.jsonl`
line:

- `agent_commit` / `agent_dirty`: the KDA checkout commit and whether any
  tracked file is modified (`--untracked-files=no`). A dirty tree stays
  attributable because the content hashes below pin the actual files.
- `prompt_sha256`: combined content hash of `prompts/task-workspace.md` and
  `prompts/basic-flow.md`.
- `tool_sha256`: combined content hash of the KDA CLI, attempt ledger,
  checker, command runner, provenance recorder and platform backend.
- `evaluator_sha256`: combined content hash of `benchmark_evidence.py` and
  `kda.py` (the checker and clock/window gate) plus every task-declared
  `--evaluator-file PATH`. The flag records task-side reference/timer content;
  it does not isolate or freeze the file (that is the next P0 change).
- `environment_sha256` and a compact `environment` block (chip, device count,
  SDK, compiler, driver/`kmd`, torch, selected device index/pci/visibility),
  read from `runs/<run_id>/environment.json` or the shared
  `runs/run_000/environment.json` next to the stage log directory.
- `prompt_files`/`tool_files`/`evaluator_files` and an `errors` list. A missing
  file or failed git command is recorded, never promoted to a stage failure.

The declared benchmark document is already snapshotted under
`attempts/attempt_NNN/declared/` by v8.1, so its raw windows, A/A, burst and
clock fields remain bound to the same attempt. The ledger line grows from
about 890 bytes (v8.1/v8.2, measured over three attempts) to 2,106 bytes for
the C500 v8.3 attempt; the provenance block costs about 1.2 KB per attempt.

## Rejected alternatives

- **A/A design fields (`aa_groups`, `aa_warmup_s`, estimator):** the evidence
  supports the need (round 9's 250 ms warm-up produced 4.6% A/A; 1.5–2 s
  fixed it), but the fields would be declarative only: a JSON checker cannot
  prove the runner used the declared groups or warm-up. The retry ledger
  records the actual effect (the failed document and its A/A problems), which
  is stronger evidence for the same cost. Revisit with a runner-side protocol.
- **Requiring `--device` for formal runs:** v7 already adds `--device` and the
  template mandates it; enforcement would need a formal-run detector and
  breaks ambient-only dev workflows. Recorded for a later round.
- **Shipping `kda_guard.sh`:** every task re-implements it (round 6 predecessor
  path confusion, round 9 `returncode`/`exit_code` guess), but it is task-side
  scaffolding, not the central v8 observation defect. Revisit after v8.
- **Hash chain across manifest/correctness/benchmark in the wrapper:** a real
  gap (only internal benchmark consistency is checked), but no observed
  failure in rounds 4–9; the attempt ledger first makes the declared evidence
  inspectable across retries.

## Tests

`python3 -m unittest discover -s tests` -> **116 tests pass** (94 before v8;
108 after v8.1/v8.2). New tests:

- `tests/test_benchmark_evidence.py`: a frozen floor requires both raw window
  arrays; a missing arm is named precisely; the floor is checked on raw
  windows even when `samples * burst` would look long enough; the 0.2 ms
  schema floor keeps raw windows optional (backward compatible).
- `tests/test_attempt_log.py` (new): attempt numbering starts at 1; a retry
  archives the previous `command.json`/stdout/stderr/artifacts/evidence check;
  task-owned files are not moved; a crashed attempt keeps its number; the
  ledger advances the sequence and ignores malformed lines; a CLI retry keeps
  the failed exit code and stdout; a failed declared `benchmark.json` (A/A
  violation) is copied to `declared/` and its problems reach the ledger; a
  missing declared JSON is recorded as `missing`; the ledger carries the
  provenance block and a declared evaluator file changes its hash.
- `tests/test_provenance.py` (new): prompt/tool/evaluator hashes are stable
  and content-bound; a missing file is recorded, not raised; a temporary git
  repository yields a 40-hex commit and a dirty flag that flips on a tracked
  edit; a non-git root records the error; the probe snapshot is found beside
  the run and its compact fields are recorded; a declared evaluator file joins
  the hash and a missing one is reported.

The existing 94 tests still pass unchanged; the latest attempt remains the
top-level evidence, so the predecessor checks and `artifacts.json` readers
are unaffected.

## C500 experiment

Ran a focused C500 validation on GPU 6 (`0000:3b:00.0`, MACA 3.8.2.6, cucc
1.0.0) with a real 16M-element fp32 scale kernel. Full evidence and the
reproduction commands are in `docs/evidence/rsi-v8/RESULTS.md`; the compact
copy is `docs/evidence/rsi-v8/{workspace,evidence}/`.

- The v7 `--device 6` pin and the `clock --wait-for/--release` handshake
  resolved GPU#6 at `1125 MHz` boost before and after the timed region.
- Build: three attempts (two experiment C++ errors, then success). Attempts 1
  and 2 are archived with their stderr; attempt 3's manifest is at the build
  root.
- Benchmark attempt 2 used `BURST=2`: raw windows 0.2030/0.2058 ms, and the
  wrapper failed with exit 5 on the 2.0 ms frozen floor and on `burst` below
  the calibrated minima (20). Its declared `benchmark.json` and
  `evidence_check.json` are preserved under `attempts/attempt_002/`; the
  ledger records the three problems.
- Benchmark attempt 3 used `BURST=64`: raw windows 6.2625/6.3493 ms, A/A
  0.0946%, clocks 1125/1125, `--check-benchmark` passed (exit 0).
- On the passing document, removing `window_ms`/`baseline_window_ms` makes
  `--window-floor-ms 2.0` fail with two "required" problems while the default
  0.2 ms floor still passes.

### v8.3 provenance run (attempt 4)

The valid benchmark was re-run through a clean detached worktree at the v8.3
commit `c56d836`, so `agent_dirty` is false, with the task's
timer/validation files declared:

```bash
--evaluator-file scripts/benchmark.sh
--evaluator-file scripts/validate.sh
--evaluator-file src/vector_scale.cu
```

Attempt 4 passed (`--check-benchmark` exit 0; burst 64; raw windows
6.2725/6.3603 ms; A/A 0.1565%; clocks 1125/1125; speedup 1.0135, still a
control). The ledger line
(`docs/evidence/rsi-v8/evidence/provenance_attempt.jsonl`) records:

- `agent_commit c56d8369…e747`, `agent_dirty false`
- `prompt_sha256 5fb47da7…95be`, `tool_sha256 0b4744e4…c257`,
  `evaluator_sha256 e6c8f1ba…e835`
- the five evaluator files (`benchmark_evidence.py`, `kda.py`,
  `scripts/benchmark.sh`, `scripts/validate.sh`, `src/vector_scale.cu`)
- `environment_sha256 71e1af4b…31fb` (C500, 8 devices, MACA 3.8.2.6, cucc
  1.0.0, KMD 2.15.9, torch 2.10.0+metax3.8.2.2, GPU 6 `0000:3b:00.0`,
  `CUDA_VISIBLE_DEVICES=6`)
- no provenance errors.

The full four-attempt ledger is
`docs/evidence/rsi-v8/evidence/benchmark_attempts_v83.jsonl`.

This validates the v8.1/v8.2 changes end-to-end and exercises the round-9
failure shape at the attempt level: a benchmark attempt rejected by a frozen
gate and re-timed, with no task-side `benchmark_fail1/2` copies. The gate here
is the window floor and burst minima; round 9's specific A/A rejection is
covered by the unit test, not this GPU run. v8.3 adds the version attribution
the deep-research report asks for; it is observation, not evaluator
isolation.

## Deep research report and v8 cross-check

The parent session published `/tmp/rsi-deep-research.md` at 2026-12-05
18:46 (110 agents, 28 sources, 140 claims, 25 adversarial verifications,
23 confirmed, 2 unverified infrastructure failures). It is a synthesis and
local mapping, not an RCT; the two unverified claims (KernelBench
contamination 3.13x→1.49x and verifier accuracies) are not used here.

| Report claim / priority | v8 evidence and position | Verdict |
|---|---|---|
| Scaffold-level RSI gains come from concrete harness mechanisms (§2.1) | v8.1–v8.3 are code-level evidence gates and observation, not prompt slogans | agree |
| RSI is non-monotonic; preserve failed attempts, roll back on a failed gate (§2.4/2.5) | v8.1 archives every attempt and its declared JSON; there is still no automatic archive utility or rollback | agree; archive/rollback missing |
| Objective/reward hacking requires evaluator isolation (§2.4) | v8.2 closes one gate hole, but the task reference/timer/held-out shapes remain writable; `--evaluator-file` only hashes them | report's P0 gap confirmed |
| Record `agent_commit`/`prompt_sha256`/`tool_sha256`/`evaluator_sha256` per attempt (§2.9/3.2) | v8.3 implements the four hashes plus the probe environment binding | agree |
| `fast_p`: promotion requires correctness AND speedup (§2.7) | `--check-benchmark` validates the benchmark document; it does not itself require `correctness.pass` (the task's `benchmark.sh` does) | partial; report's point stands |
| Knowledge return via `wiki_candidates.jsonl`; KDA does not edit the Wiki (§2.12/3.7) | an inherited, uncommitted workspace change adds `KERNELWIKI_CHECKOUT` and a "Wiki discoveries" section; it is left untouched | agree; not committed here |
| Round-10 v7-vs-v8 paired A/B is P0 #1 (§7) | not run in this session; round-10 is another agent's Wiki evaluation and was not used | planned separately |
| The report's local mapping (§2.11) of v8.1/v8.2 and its gaps | matches the evidence in this document | agree |

Conflicts and caveats:

- The report puts the A/B before the observation schema. This session did the
  observation schema first because the A/B needs the four version hashes to
  attribute a result to a scaffold version; the A/B itself remains the next
  evaluation round.
- The report's environment block asks for chip/device/SDK/compiler/driver/
  torch. v8.3 records exactly those compact fields and binds the full probe
  snapshot by path and hash.
- "Evaluator cannot be modified" is a structural change. v8.3 only makes
  evaluator drift observable (`evaluator_sha256`); the P0 evaluator-isolation
  change (reference/timer/held-out shapes unwritable or a mechanical task-diff
  check) is still open.
- The report's `fast_p` gate is stronger than the wrapper: the current
  `--check-benchmark` does not read `correctness.json` or require its `pass`.
  This is a candidate for the next change.
- The report warns that fixed task suites overfit and that model transfer is
  uncertain; our evidence is one C500 control run, not a performance result.

## Round-10 and Wiki boundary

`metax-eval/round-10/` belongs to another agent's Wiki evaluation: its
`setup_round10.py` now contains `KERNELWIKI_CHECKOUT` and "For the Wiki under
evaluation", and the directory is untracked. It was read (as instructed)
but not run, modified or committed; none of its task workspaces were reused.
The KDA v7-vs-v8 A/B belongs in a separate directory, for example
`metax-eval/round-kda-v8-ab/`; if it reuses the four operator definitions,
they must be copied with the source recorded, and the two arms need separate
clean KDA checkouts (v7 `94456dc`, v8 `c56d836` or later). All Wiki-related
files are left untouched; the inherited `prompts/task-workspace.md` hunk
(`KERNELWIKI_CHECKOUT` + "Wiki discoveries") remains uncommitted because its
ownership is external and unconfirmed. The v8.3 C500 evidence was therefore
collected from the clean `c56d836` worktree, whose `prompt_sha256` covers
the committed KDA prompts without that hunk.

## Result summary

| Item | Outcome |
|---|---|
| v8.1 attempt-scoped evidence | implemented, 10 tests, C500 retries archived and in the ledger |
| v8.2 frozen-floor raw windows | implemented, 4 new tests, C500 short-window attempt rejected |
| v8.3 attempt provenance | implemented, 7 module tests + 1 CLI test, clean C500 attempt records commit/prompt/tool/evaluator/environment hashes |
| full suite | 116 pass |
| C500 validation | build/validate/benchmark completed; failed attempt preserved; valid attempt passed; v8.3 attempt 4 passed with a clean provenance block |
| commits | v8.1/v8.2 `8f9c6e2`; v8.3 `c56d836`; report and evidence follow-ups on `rsi/v8` |

## Next step

1. **P0 evaluator isolation (report §2.4/3.4).** Put the task reference, timer,
   held-out shapes and task suite on the unwritable side, or add a mechanical
   pre-run diff check that refuses changes to reference/benchmark scripts,
   tolerances and thresholds. Bind `correctness.pass` and the correctness
   binary into the benchmark check (`fast_p`: correctness AND speedup). This
   is the report's strongest structural gap and the next single major change.
2. **P0 round-kda-v8-ab paired A/B (report §2.9/§7).** A separate directory,
   not `round-10` (another agent's Wiki evaluation). Copy the four operator
   definitions with the source recorded, use two clean KDA checkouts (v7
   `94456dc`, v8 `c56d836` or later), equal GPU/attempt budget, pre-registered
   metrics (correctness rate, final speedup, A/A failures, retries, wall
   clock, tokens) and median + 95% CI. The v8.3 ledger supplies the version
   hashes the A/B needs.
3. **P1 staged gates, archive utility and knowledge return.** Build/hash →
   discriminating negative → contract workloads → held-out sweep, with each
   failure kept as an attempt; archive candidates that pass compile and
   correctness even if slower; KDA writes `wiki_candidates.jsonl` only. The
   Wiki side is another agent's responsibility; no Wiki file was changed.
4. **Revisit the v8 rejected items.** Runner-side A/A design protocol
   (groups, warm-up, estimator), a shipped `kda_guard.sh` skeleton (round 9
   still guessed the predecessor `exit_code` key), and a cross-file hash-chain
   check against the build manifest.

## v9 follow-up

The commit-by-commit review of `56a12a2^..d401cea` and the v9 contract fixes
(required per-arm burst minima, `device.visibility` binding to `--device`,
run-scoped fresh clock markers via `--fresh-after`) are in
`docs/rsi-commit-review.md`, with the
C500 and negative-check evidence under `docs/evidence/rsi-v9/`. This document
remains the v8 process record.
