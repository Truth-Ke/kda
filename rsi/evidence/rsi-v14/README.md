# RSI v14 evidence index

Campaign `rsi-v14-generalization`; frozen manifest
`62d9c9d2249c69fd7877a5d7d39e1c413ad05caa960bf7e3c42b0325e496b5d7`;
split `c7618bb138216faa30ecfa6df99c8c8cb55a5ad730b7e84d0aa7542cc370e1ea`;
freeze record `ca974f17eddf40577993eeaa048c9992ee1f3ed921aab576cd30e0779dc9ee00`;
KDA code `8a111ac`, 200 unit tests; Wiki commit `a732292396d61d1dadf14d689c6c5b0d40a05a8b`.
The live campaign is at `metax-eval/round-cont-opt/campaign-v14/`; the
workspaces are under `metax-tasks/v14/` (outside the KDA repository).

## Measured families

- `package-mctlass-dense-gemm.json`, `task-mctlass-dense-gemm.yaml`,
  `held_out-mctlass.json` — mctlass v14 package (7 workloads, GPU 2).
- `package-mcoplib-moe-gate.json`, `task-mcoplib-moe-gate.yaml` — mcoplib v14
  package (5 benchmark workloads + 4 correctness-only edge cases, GPU 1).
- `ledger-mctlass.jsonl`, `ledger-mcoplib.jsonl` — final campaign ledgers:
  11/11 and 10/10 entries with `agent_commit=8a111ac`, `agent_dirty=false`;
  no failed formal measured entry. The per-stage results are in
  `stage-log.jsonl` and `verification.json`.

## Unseen test family

- `package-mcflashinfer-batch-decode.json`,
  `task-mcflashinfer-batch-decode.yaml`, `ledger-mcflashinfer.jsonl` — the
  pinned McFlashInfer paged batch-decode template. It is test-only, ran after
  `selection.json`, and is not a selection or duel input. The template's
  correctness passed; its benchmark is a descriptive self-A/A observation.
- The family is unseen to KDA: no prior workspace/package/ledger/run. Its
  source is a pinned Wiki template (`4d23f89…`), so this is a template
  observation, not optimization-transfer evidence.

## Campaign records

- `campaign.yaml` — frozen manifest: two measured families, one test family,
  13 workloads, 24 paired items, K=1, MDE 3.0%, one campaign-level duel pair
  per measured family.
- `campaign-freeze.json` — manifest/package/task/evaluator/Wiki hashes and the
  freeze timestamp; `campaign-freeze-check` returns 0.
- `variance-pilot.json` — pre-campaign A/A estimator pilot; chose
  `arm-median-half-split` (max 0.150% vs 0.405% legacy) with the threshold
  unchanged.
- `selection.json`, `decisions.jsonl` — measured selection and test decision;
  the selected candidates match the pre-registered duel pairs.
- `paired-stats.json` — 24 A/A-adjusted paired items, pooled and per family.
- `experience.jsonl` — per-stage records plus three benchmark summaries and a
  campaign-level `token_accounting` record.
- `issues.jsonl` — four v14 records: the mcoplib after-clock idle, the
  mcflashinfer dev device default, the duel-run collision, and the test
  template protocol limitation.
- `verification.json` — freeze, rounds, duels, selection, test family,
  workspace/benchmark checks and all negative controls.
- `token-usage.json` — campaign-level agent token accounting from the session
  transcript: 59,125,289 tokens (227 assistant messages; 58,910,190 input,
  215,099 output). Per-stage counts are `not_instrumented`.
- `stage-log.jsonl` — 25 runner records incl. one preserved wrapper failure
  (relative selection path) before the successful test build.
- `WIKI_ISSUES.md`, `wiki_candidates.jsonl`, `query-regression.jsonl` — v14
  Wiki handoff; the same issues are appended to the shared
  `metax-eval/round-kda-v8-ab/WIKI_ISSUES.md`.

## Headline results

| Family | run_001 | run_002 | run_003 | Selection | Campaign duel |
|---|---|---|---|---|---|
| mctlass | 1.0016x | candidate_001 1.7871x | candidate_002 1.0122x | candidate_001 | 6 wins / 0 regressions, +37.90%, same-binary |
| mcoplib | 0.9999x | candidate_001 0.9979x | candidate_002 1.1096x | candidate_002 | 2 wins / 0 regressions, +5.64%, two-module |
| mcflashinfer (test) | — | template_baseline | — | not used | not used |

All measured benchmark checks pass; clocks 1125/1125 MHz; the arm-median A/A
maxima are 0.183% (mctlass) and 0.038% (mcoplib), under the frozen 3.0% gate.
The mctlass selection CI is 1.5671 [1.3976, 1.7571] (MDE-positive); the
mcoplib selection CI is 1.0469 [0.9764, 1.1225] (descriptive). The held-out
template median is 0.013624 ms with A/A 0.0587%, bound to GPU 1.

Paired 24-item A/A-adjusted CI: 1.2023 [1.0987, 1.3156] pooled (descriptive);
mctlass 1.3513 [1.1976, 1.5247]; mcoplib 1.0209 [0.9877, 1.0552]. The pooled
number mixes families/candidates and is not a promotion claim.

Negative controls: freeze edit, split hash, package hash, one measured family,
missing/duplicate duel pair, test workload in validation, test without
selection, duel pair mismatch, `valid=false` duel, test workload in a duel,
and strict same-binary check on the two-module mcoplib duel all exit 5; valid
test with selection, measured validation, campaign two-module duel, mctlass
campaign duel and freeze check exit 0. All three workspace checks and the two
campaign benchmark checks exit 0.

The v14 Keep is a campaign-mechanism Keep: the unseen family is a template
observation, not proof that optimization transfers; the mcoplib selection is
descriptive; the two-module duel is not the strict v12 same-binary artifact;
the test template uses its own A/A protocol; per-stage tokens are not
instrumented.
