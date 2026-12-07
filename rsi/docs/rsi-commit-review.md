# RSI commit review (`56a12a2^..d401cea`) and v9 follow-up

This is a critical review of the 21 commits that built the MetaX KDA from the
initial fork adaptation through v8.3. It uses the round-4…round-9 READMEs and
OBSERVATIONS, the round-8/9 `KDA_ISSUES.md` files, the v8 C500 experiment,
and the deep-research report (`/tmp/rsi-deep-research.md`, 2026-12-05 18:46).
The question for each commit is not "does it look rigorous?" but "did an
observed failure require it, and does the mechanism earn its interface?".

The review found **two contract-enforcement gaps and one stale-marker risk**
in the current code; v9 fixes them below. It also lists the deliberate
non-defenses: things the project could add but should not, with reasons.

## Commit table

`Keep` = evidence justifies it. `Simplify` = the mechanism works but carries
duplication or over-specification. `Fix` = a concrete gap found in this
review and fixed in v9.

| # | Commit | Intent | Evidence | Conclusion | Residual risk / over-defense |
|---|---|---|---|---|---|
| 1 | `56a12a2` | MetaX fork: remove NVIDIA skills/export, add MACA backend, docs, tests | The baseline used by rounds 1–9; no NVIDIA targets remain | Keep | Hard-coded `/opt/maca` default with env override; the fork is broad but the repository boundary is explicit |
| 2 | `e52102e` | Task-workspace contract and evidence schemas | Rounds 4–9 used the schemas; rounds 6/7 still exposed field ambiguity | Keep; simplify | The template grew from 274 to 659 lines and repeats `docs/agent-flow.md`; repetition is a format-drift risk (deep report §2.5). The checker now enforces many fields, so prose can shrink later |
| 3 | `e81dbb3` | Absolute KDA path in task commands | Workspaces have different depths; rounds 4–9 ran unchanged | Keep | The path is environment-specific; `$KDA` remains the variable the caller sets |
| 4 | `71cfedf` | Isolate the task input context; add platform facts | Round-5 agents read the task repo history and saw the RSI commit message; rounds 4–5 probes | Keep | Context isolation is a prompt rule, not a mechanical check; the neutral initial commit was an external fix, not a KDA gate |
| 5 | `7e76ed2` | Correct C500 facts from measured probes (event floor, API surface) | `docs/evidence/c500-api-surface/`; used by rounds 3–9 | Keep | Measurements are host/date-specific; the docs keep the version caveat |
| 6 | `48660cc` | Bind stage evidence to run-scoped source/binary hashes | Rounds 4–5 hash chains; round 5 found the missing run-scoped source archive | Keep; simplify | The chain is still task-side shell. A wrapper-side cross-file chain was rejected (below) until an observed failure |
| 7 | `7cbeae9` | Probe mx-smi bus ids and the selected physical device | Round-4 visibility; round-8 ambient-visibility issues | Keep | `clock` resolves only a single visibility token; v7 fails when `--device` is unresolved |
| 8 | `6647b11` | Machine-check the build manifest | Round-4 manifest validation; v8 experiment attempt 1/2 missing manifests | Keep | The wrapper checks JSON parse/freshness, not the manifest schema (hashes/device). Task-side; no observed failure yet |
| 9 | `13efec0` | Platform-note line wrap and date | Documentation only | Keep | None |
| 10 | `1d17696` | Formal-run provenance and frozen measurement contract (v4) | Rounds 5–6: `KDA_STAGE`/`KDA_LOG_DIR`, predecessor evidence, freshness | Keep; simplify | `kda_guard.sh` is task-side and duplicated; round 9 guessed `returncode` vs `exit_code`. Shipping a skeleton was rejected for now (below); no wrapper-side formal-run detector |
| 11 | `568b0bf` | XCORE clock state and benchmark validity (v5) | Round-5 int8 428/1125 MHz, 50% kernel swing; round-6 class drift | Keep | External sampling was reinvented per task → v7 handshake; stale markers were not handled → v9 fix |
| 12 | `132deaa` | Dev-run exemption and log-dir requirement | Rounds 5–6 `run_dev*` ambiguity | Keep | Convention only; dev scripts must `mkdir -p` themselves |
| 13 | `81bd91f` | Clock comparator and sampling point (v5.1) | Round-7 1125/1125 MHz, class/spread rule | Keep | Thresholds are empirical (idle ≤500, boost ≥900); a wrong sampling point is still possible if the task misuses markers → v9 |
| 14 | `edf3110` | Machine-check benchmark evidence; canonical burst fields (v6) | Round-8 adoption; rounds 6/7 field misreads | Keep; fix | The checker treated the two per-arm minima as optional although the contract requires them (`_check_burst`) → v9. The 0.2 ms floor was below the task floor → v7/v8 |
| 15 | `94456dc` | Device pin, frozen floor, clock handshake (v7) | Round-8 4/4 tasks' `KDA_ISSUES`; round-9 external sampling cost; v8 C500 validation | Keep; fix | The frozen floor was bypassable without raw windows → v8.2; `device.visibility` was not bound to `--device` → v9; stale markers → v9. v7 was not used by a full operator round, so the C500 experiment is its first end-to-end evidence |
| 16 | `8f9c6e2` | Attempt ledger and raw-window floor (v8.1/v8.2) | Round-9 manual `benchmark_fail1/2`; v8 C500 attempts 1–3 | Keep | Declared artifacts are hash-recorded but only declared JSON is copied; no automatic rollback/archive utility; ledger ~890 B/attempt |
| 17 | `b01e402` | v8 evidence and C500 validation docs | The v8 experiment | Keep | Evidence copies absolute external paths |
| 18 | `9583d99` | Report references | Documentation | Keep | None |
| 19 | `2ae13d8` | Experiment interpretation | Documentation | Keep | None |
| 20 | `c56d836` | Attempt provenance: agent/prompt/tool/evaluator (v8.3) | Deep report P0 #2; v8.3 C500 attempt 4 | Keep | `--evaluator-file` is observation, not isolation; evaluator isolation remains open; ledger +1.2 KB/attempt; `agent_dirty` is true in the shared worktree because of the inherited prompt hunk |
| 21 | `d401cea` | v8.3 evidence and deep-research cross-check | The v8.3 run | Keep | Round-10 A/B and evaluator isolation remain next |

## Deliberately rejected over-defense

These were considered and rejected during v8 or this review. They are listed
here so a future round does not reintroduce them as "more rigor" without new
evidence.

- **Declarative A/A design fields (`aa_groups`, `aa_warmup_s`, estimator).**
  The evidence supports the need (round 9: 250 ms warm-up gave 4.6% A/A;
  1.5–2 s fixed it), but a JSON field cannot prove the runner used it. The
  attempt ledger records the actual failure and the declared document; a
  runner-side protocol is the right future mechanism. Not added.
- **Forcing `--device` on formal runs.** v7 already makes `--device` the
  supported pin and the template passes it. Enforcing presence needs a
  formal-run detector and rejects ambient-only dev workflows. v9 instead
  binds the recorded visibility to `--device` when the caller provides it;
  that is contract enforcement, not a new requirement.
- **Shipping `kda_guard.sh`.** Every task re-implements the guard, and round 9
  guessed the predecessor `exit_code` key. But the guard is task-side
  scaffolding, not a KDA gate; a shipped skeleton is a P1 convenience. It
  does not prevent a task from not sourcing it.
- **Cross-file hash chain in the wrapper** (manifest → correctness →
  benchmark). The v8.1 declared-JSON snapshots and the task-side chain cover
  the current evidence; no round-4…9 run failed this way. A wrapper-side chain
  adds coupling between task files; wait for an observed failure.
- **Copying every `--artifact` into the attempt archive.** Only declared JSON
  is snapshotted. Binaries are large and the recorded hash pins them; copying
  them would multiply storage for no diagnostic value.
- **A separate `kda_version` file.** `provenance.agent_commit` plus the
  content hashes answer the same question with less surface.
- **Requiring raw windows at the 0.2 ms schema floor.** Only a frozen floor
  above 0.2 ms requires them; the schema floor stays backward compatible.
- **Deleting stale clock markers instead of refusing them.** Deleting a valid
  READY (runner already waiting) would deadlock the sampler, and deleting GO
  after the runner saw it cannot undo an early release. Refusing a
  pre-existing marker is the minimal safe response (v9).
- **Bus-id-level `--device` input.** The wrapper pins the logical visibility
  and the probe records the physical bus; a bus-id input is new surface with
  no observed failure.

## v9 contract fixes

### 1. The two per-arm minima are required

`edf3110`'s `_check_burst` only compared `burst` against minima that were
present. The template's benchmark schema and the rounds' own calibration
record both minima, but a document that omitted them passed. v9 makes a
missing `burst_candidate_min` or `burst_baseline_min` a problem with a
precise message; the relation `burst >= max(minima)` is checked when both are
valid. This enforces the existing contract; it adds no new field.

Tests: `test_missing_candidate_minimum_fails`,
`test_missing_baseline_minimum_fails`, `test_both_minima_are_required`,
`test_invalid_minimum_fails`; the valid fixtures now carry both minima.

### 2. `device.visibility` is bound to the wrapper device

`check_benchmark` now takes `expected_device: int | None`. `kda.py run`
passes `args.device`; `check-benchmark` has an optional `--device N` for an
archived document. A numeric `CUDA_VISIBLE_DEVICES=N` /
`MACA_VISIBLE_DEVICES=N` must equal the expected device; a UUID or
multi-device value fails the binding; without `--device` the binding is
skipped. `evidence_check.json` records the expected device. This catches a
document whose device block was copied from another device, which round 8's
ambient-visibility issue showed was plausible.

Tests: `test_expected_device_matches_cuda_visibility`,
`test_expected_device_matches_maca_visibility`, `test_expected_device_mismatch_fails`,
`test_expected_device_none_skips_binding`,
`test_expected_device_requires_numeric_visibility`,
`test_check_command_expected_device`, `test_run_check_benchmark_expected_device`.

### 3. Stale clock handshake markers are refused

Risk analysis: the benchmark log directory is reused on retries (routine:
rounds 5–9), and the marker paths live in it. If a previous attempt left
`clock_before.ready`, the sampler samples immediately instead of after the
current warm-up; if the GPU is still boosted from the previous work, the
sample can falsely certify a warm state that is not the measured one. If a
previous attempt left `clock_before.go`, the runner does not spin; it starts
the timed windows while the sampler may still be sampling, so the "before"
sample can be concurrent with or after the first window. The same applies to
`clock_after.go`: the runner can exit before the post-warm sample, which is
the post-exit decay the contract warns about. A stale marker therefore makes
the clock evidence untrustworthy, not merely inconvenient.

The first v9 cut refused any marker that already existed at clock start. That
has a startup race: the stage script starts the runner before the sampler,
and if the runner reaches READY during Python startup the fresh marker looks
pre-existing and is refused. The v9 C500 positive run only won the 1.5 s
warm-up vs process-start race; it did not prove the check was correct.

v9.1 adds a run-scoped cutoff, `--fresh-after EPOCH`: the stage script removes
`*.ready`/`*.go`, records the epoch after the removal, and passes it to both
clock commands. Only a marker whose mtime is older than the cutoff is stale;
a READY created after the cutoff belongs to the current run and is accepted
(the sampler samples immediately, then releases). Without `--fresh-after`,
the v9 absolute refusal remains, so an unupdated caller fails visibly rather
than silently trusting a stale marker.

Why this option:

- (a) starting both samplers before the runner is also valid, but it changes
  the task protocol and depends on script order; the cutoff is local to the
  clock, keeps the existing order and is directly testable. The prompt
  handshake now documents the cutoff.
- (c) reverting the check loses a real evidence risk (a stale READY can
  sample a boosted but wrong state; a stale GO can race the timed windows).
- Deleting markers stays rejected: deleting a valid READY would deadlock the
  sampler, and deleting GO after the runner saw it cannot undo an early
  release.

Tests: `test_clock_rejects_a_preexisting_wait_marker`,
`test_clock_rejects_a_preexisting_release_marker`,
`test_clock_samples_after_a_fresh_marker`,
`test_clock_accepts_a_marker_created_after_fresh_after` (the requested
"marker exists before clock start but belongs to this run" case),
`test_clock_rejects_a_marker_older_than_fresh_after`, and
`test_clock_rejects_a_stale_release_marker_with_fresh_after`.

## v9 tests and C500 evidence

- Full suite: **132 tests pass** (116 before v9; 16 new/updated).
- C500 validation (clean detached worktree at v9 `67018f3`, GPU 6
  `0000:3b:00.0`): attempt 5 passed with `expected_device: 6`, floor 2.0,
  burst 64, raw windows 6.2804/6.3654 ms, A/A 0.1364%, clocks 1125/1125;
  provenance `agent_commit 67018f3…ef46`, `agent_dirty false`, no errors.
  The full evidence is in `docs/evidence/rsi-v9/` (RESULTS.md, the five-attempt
  ledger, the provenance line and the negative-check outputs).
- v9.1 race-forced C500 run (clean worktree at `64343db`): attempt 6 with
  `CLOCK_START_DELAY_S=2` forced the runner to reach READY before the sampler
  started; it passed with burst 64, raw windows 6.2684/6.3598 ms, A/A
  0.1181%, clocks 1125/1125. Attempt 7 without the delay also passed
  (6.2743/6.3596 ms, A/A 0.2327%). Both ledger lines record
  `agent_commit 64343db…`, `agent_dirty false`, no errors; the updated
  validation script is `docs/evidence/rsi-v9/workspace/benchmark.sh`.
- Negative checks on the same archived document: minima removed -> exit 5
  with the two required-minimum problems; visibility
  `CUDA_VISIBLE_DEVICES=5` with `--device 6` -> exit 5, with `--device 5` or
  no `--device` -> exit 0; a pre-existing READY or GO without the cutoff ->
  exit 3 with the stale-marker message, before any clock sample.
- The v9.1 tests include the requested pre-existing-but-current marker:
  `test_clock_accepts_a_marker_created_after_fresh_after`, plus
  `test_clock_rejects_a_marker_older_than_fresh_after` and
  `test_clock_rejects_a_stale_release_marker_with_fresh_after`.
- `prompts/task-workspace.md` now carries the full handshake: remove the
  markers, record `FRESH_AFTER=$(date +%s.%N)`, and pass
  `--fresh-after "$FRESH_AFTER"` to both clock commands. The change was made
  in a clean detached worktree and cherry-picked to `rsi/v9` (`7f3433e`), so
  the external uncommitted Wiki hunk in the main worktree was never staged or
  overwritten. `docs/agent-flow.md`, `docs/metax-platform.md`, `README.md` and
  the validation script carry the same protocol.

## Next step

- **P0 evaluator isolation** (deep report §2.4/3.4): reference/timer/held-out
  shapes unwritable or a mechanical task-diff check; bind `correctness.pass`
  into the benchmark check (`fast_p`).
- **P0 round-kda-v8-ab paired A/B**: separate directory, copied task
  definitions with source recorded, two clean KDA checkouts (v7 `94456dc`,
  v9 or later), pre-registered metrics and equal budget. `round-10` is another
  agent's Wiki evaluation and is not used.
- **P1 staged gates / archive utility / `wiki_candidates.jsonl`**: KDA
  produces records only; the Wiki is another agent's.
