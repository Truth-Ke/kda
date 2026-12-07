# RSI v20 — campaign evidence integrity, measured vLLM and a fifth-library unseen test

Status: planned on branch `rsi/v20` from `rsi/v19` at `c70679e`. This document
is written before implementation; the result is appended only after the C500
evidence exists.

v20 makes one major, reversible KDA change: a campaign-evidence collector and
self-check. The live campaign directory must be self-contained: the stage log
is collected from the live run ledgers, every required record must exist in the
campaign directory, and the freeze/preflight/lineage/selection/test-decision
hashes and the formal-stage provenance must agree with what the campaign
declares. v20 also closes four smaller v19 gaps: the pytest collection
boundary, the freeze code/tool-content binding, the helper-build replay policy
and the v19 evidence gaps as first-class issues. The evaluation carries six
measured families (the v19 vLLM-MetaX family becomes measured; min-p and
flashattn are retained) and adds a fifth-library unseen test from
TileKernels-Metax.

## Scope

### 1. Campaign-evidence collector and check (the major change)

v19's live `campaign-v19/` had no `stage-log.jsonl`; only the
`docs/evidence/rsi-v19/` copy existed, and the test command collected the Wiki
submodule. Both are evidence-integrity defects, not operator defects.

- `scripts/campaign_evidence.py` is a small deep module with two operations.
  `collect` concatenates the live `ledgers/*.jsonl` (sorted by ledger name, in
  line order) into `stage-log.jsonl` and returns the source ledger hashes;
  `check` verifies the live campaign directory against the loaded contract.
- Required live records: `campaign-preflight.json`, `campaign-freeze.json`,
  `campaign-lineage.json`, `selection.json`, `test-decision.json`,
  `verification.json`, `experiments.jsonl`, `experiments_check.json`,
  `issues.jsonl`, `decisions.jsonl`, `experience.jsonl`, `stage-log.jsonl` and
  at least one `ledgers/*.jsonl`. A record that exists only in
  `docs/evidence/` is missing.
- Hash and identity checks: the checked directory is the freeze/lineage
  manifest directory; the freeze's preflight path and hash point at the live
  preflight and its manifest/split/campaign ids match; the lineage record's
  spec path/hash and manifest hash point at the live records and it passed;
  the verification record passed and every `*_sha256` binding it declares
  (`manifest`, `freeze`, `preflight`, `lineage`, `selection`,
  `test_decision`) matches the live file; the experiment check passed and
  names the live experiment ledger; the selection and test decision carry the
  campaign id and the right phases.
- Stage-log checks: the live stage log must equal the canonical concatenation
  of the live ledgers; every record names a `stage`; every formal record's
  `log_dir` must exist and its stage `attempts.jsonl` must carry the same
  attempt number and exit code. The check therefore fails a hand-written log,
  a stale log or a log whose runs were never staged.
- Freeze-code binding: the freeze record carries `tool_sha256`, the combined
  provenance tool hash, and `kda_commit` of a clean checkout. Every formal
  stage's provenance `agent_commit`/`tool_sha256` must equal the freeze's and
  `agent_dirty` must be false. A post-freeze tool change is explicit.
- CLI: `kda.py campaign-evidence --campaign CAMPAIGN [--collect] [--output
  OUT]` (alias `check-evidence`); exit 5 on any missing or mismatching record.
- Tests: collection order/hashes, a missing record, a docs-only copy, a
  stage-log/ledger mismatch, a stage-log line whose run attempt is absent, a
  freeze tool/commit mismatch, a formal dirty stage, a verification hash
  mismatch, and the CLI collect/check/pass/fail paths.

### 2. Test collection boundary

`python3 -m pytest -q` from the repository root collected the
`skills/MetaX-KernelWiki/...` tests when the submodule is checked out. Add a
`pytest.ini` with `testpaths = tests` (and a comment naming the KDA suite), so
both `python3 -m pytest -q` and `python3 -m unittest discover -s tests` run
only the KDA tests. A test asserts the config and that the documented commands
agree.

### 3. Freeze code/tool-content binding

The v19 freeze recorded `kda_commit = 1a76a96`, but the build guard's
`source_files` list-shape fix needed by the mcoplib manifest landed as
`ae873ff` after the freeze. v20 makes the freeze code explicit instead of
leaving it to prose:

- `kda.py campaign-freeze --campaign M --preflight P --output F` writes the
  freeze: campaign/manifest/split ids, the preflight binding, the package
  hashes, the variance pilot and the lineage hash, plus `kda_commit`,
  `tool_sha256` and `tool_files` from `provenance`. It refuses a dirty tracked
  worktree: the freeze must name a clean commit.
- `campaign.check_freeze` verifies the declared `tool_sha256` against the
  current tool content when the caller supplies it, and the campaign-evidence
  check binds every formal stage's provenance to the freeze.
- Tests: clean freeze record, dirty-tree refusal, missing/wrong preflight,
  tool-hash mismatch after an edit, and a formal stage with a different
  commit/tool hash.

### 4. Helper-build replay policy

v19's guard caught a non-reproducible mctlass all-arm duel helper build; the
helper was rebuilt without the replay. A helper build is not a lineage arm, so
a replay is not required, but the choice must be declared:

- `kda.py run --build-guard --build-guard-replay-not-required REASON` records
  `replay: {mode: "not_required", reason}` in the guard record next to the
  pre/post phases; `--build-guard-idle-rebuild` records `mode: "required"`;
  without either the mode is `optional` and the record says so. The flag
  requires a non-empty reason and is exclusive with the idle replay.
- The lineage-evidence gate is unchanged: a lineage arm under a
  `policy.build_guard.idle_rebuild: required` campaign still needs a matching
  rebuild. A helper build is outside that set and can be declared
  `not_required` with its reason.
- Tests: record modes, reason required, mutual exclusion, and that a
  `not_required` helper record does not satisfy a required lineage arm.

### 5. Continuous optimization: vLLM-MetaX measured

The v19 hidden `silu_and_mul` family becomes measured with the v19 package
evaluator and workspace. `candidate_001` (flat vector-grid) is the incumbent;
the v19 result (main 1.0286, hidden2048 1.0542, hidden4096 1.0821, fp32 0.9991,
short 1.0264) is the baseline. A v20 challenger must preserve or improve the
four winning workloads and the fp32 tie.

The experiment modifies only the memory access mapping: a two-vector-per-thread
arm (`vec2`) halves the thread count and index arithmetic while issuing two
independent 128-bit gate/up loads and two stores. The experiment is recorded in
the v20 checked experiment ledger with raw ABBA evidence; the challenger is
derived from its outcome (a refuted vec2 hypothesis sends the incumbent to the
duel, not a new claim). The ten measured arms are rerun; the vLLM family gets
one pre-registered duel pair.

### 6. New unseen test: the fifth library

TileKernels-Metax at `0266ab7` (`tile_kernels/transpose/batched_transpose_
kernel.py`, `batched_transpose`) is the fifth library. No prior KDA task,
package, campaign ledger or run uses TileKernels-Metax or a batched transpose;
it is not TileOPs, McFlashInfer, flashattn or vLLM-MetaX, and not the excluded
set (mctlass, mcoplib, softmax, FlashMLA, cumprod, rmsnorm, gemm).

- Baseline class `library-baseline`: the library's 128x128-tile work mapping
  (256 threads, 4x4 per-thread register block, padded shared tile) ported to a
  standalone CUDA-C++ runner.
- Candidate: the library tile size and 4x4 register block with the padded
  shared tile replaced by an XOR-swizzled tile (bank-conflict-free without
  padding). A 64x64-tile development arm was refuted by the development
  benchmark (it lost 11-16% on the 16-bit workloads), so it is not the
  candidate; it stays in the runner as a development arm.
- Correctness: independent NumPy reference on the raw bits; exact for every
  dtype; negatives (no transpose, transposed batch order, truncated tile,
  ignored tail, stride ignored) and invariants (input unchanged, repeat calls
  bit-equal, invalid shape rejected).
- Workloads: `main` (B=32, 1024x1024 fp16), `large` (B=8, 4096x4096 bf16),
  `wide` (B=16, 512x4096 fp16), `tall` (B=16, 4096x512 bf16), `fp32`
  (B=32, 1024x1024 fp32).
- Test-only: never in measured workloads, selection or a duel; runs only after
  `selection.json`. If the package or candidate cannot be built, the campaign
  records the blocker and stops without a generalization claim.

### 7. Campaign and evidence

Campaign `rsi-v20-continuous`: frozen manifest, checked preflight, clean-commit
freeze with tool hashes, candidate lineage, six measured families (mctlass,
mcoplib, block-sparse, min-p, flashattn, vLLM) and one fifth-library test. Two
measured arms per family, `k_repeats=1`, 32 measured workloads, 64 paired
items. Every measured family has one pre-registered duel pair; the test
package has none. The frozen A/A estimator and 3.0% threshold are reused. The
build guard policy keeps the pre/post verification for every lineage arm; the
cheap families replay. Freeze check before every formal stage; test after
selection. Negative controls: freeze without preflight, preflight mismatch,
lineage id/run/hash mismatch, missing incumbent, duplicate id, test workload
in validation, test without selection, duel pair mismatch, test-package duel,
build guard missing/failed/different manifest, a live record missing, a
docs-only campaign, a stage-log/ledger mismatch and a post-freeze tool edit.
The v19 evidence is not edited.

## C500 plan

| Role | Family/library | Package | Workspace | Device | Runs |
|---|---|---|---|---|---|
| measured | mctlass dense GEMM | `mctlass-dense-gemm-v14` | `metax-tasks/v20/mctlass-dense-gemm` | 2 | run_001..002, duel run_004 |
| measured | mcoplib fused-MoE gate | `mcoplib-moe-gate-v14` | `metax-tasks/v20/mcoplib-moe-gate` | 1 | run_001, run_003, duel run_005 |
| measured regression | McFlashInfer block-sparse offsets | `mcflashinfer-block-sparse-offsets-v17` | `metax-tasks/v20/mcflashinfer-block-sparse-offsets` | 1 | run_001..002, duel run_003 |
| measured | TileOPs min-p mask | `tileops-min-p-mask-v19` | `metax-tasks/v20/tileops-min-p-mask` | 1 | run_001..002, duel run_006 |
| measured | flashattn layer norm | `flashattn-layer-norm-v19` | `metax-tasks/v20/flashattn-layer-norm` | 1 | run_001..002, duel run_007 |
| measured | vLLM-MetaX silu-and-mul | `vllm-silu-and-mul-v20` | `metax-tasks/v20/vllm-silu-and-mul` | 1 | run_001..002, duel run_008 |
| test (unseen) | TileKernels batched transpose | `tilekernels-batched-transpose-v20` | `metax-tasks/v20/tilekernels-batched-transpose` | 1, after selection | run_001 candidate + baseline |

- Benchmark protocol unchanged: KDA ABBA, 8 groups, 2.0 ms window floor,
  2.5 ms burst target, frozen 3.0% A/A threshold, shared burst, XCORE warm
  handshake, same source/build/binary/environment.
- The vLLM challenger experiment lives in `campaign-v20/experiments.jsonl`
  with raw files in the workspace.
- Token accounting: per-stage tokens are not instrumented; the campaign total
  and each stage's attempts are recorded, stated as such.

## Tests

- New: `tests/test_campaign_evidence.py` — collection, required records,
  docs-only copy, hash bindings, stage-log/attempt coverage, freeze
  commit/tool binding, CLI collect/check/pass/fail.
- Extended: `tests/test_campaign.py` — freeze record and tool hash; v20 build
  guard replay policy in `tests/test_build_guard.py`.
- New: `tests/test_pytest_boundary.py` — the collection config.
- Existing v19 suite stays green; report the new count.

## Generalization plan

The six measured families are seen; they are not transfer evidence. The
TileKernels-Metax batched-transpose family is a fifth, disjoint library family,
hash-bound at freeze, absent from selection/duel, and run only after
selection. The unseen test must produce a novel candidate source, correctness
(positive matrix + negatives + invariants), source/binary hashes,
device/clock evidence and an in-process benchmark against the pinned baseline.
If no real unseen task can be built or the candidate cannot pass correctness,
record the blocker and stop without a generalization claim.

## Keep/Revise/Reject

Keep if: the campaign-evidence check fails a missing live record, a docs-only
copy, a stage-log/ledger mismatch, a hand-written stage log and a mismatch with
the freeze/preflight/lineage/selection/test-decision hashes; the live campaign
is self-contained; the pytest command collects only the KDA suite; the freeze
names a clean commit and its tool content, and a post-freeze tool edit is
rejected; the helper-build replay policy is explicit and the lineage arms stay
strict; the v19 gaps are first-class issues; the vLLM family is measured with
a recorded checked experiment and its challenger is derived from the outcome;
all six measured families are rerun with one duel pair each and 64 paired
items; the fifth-library test is established, hash-bound, absent from
selection/duels, and produces a novel correct candidate with a benchmark; and
no operator branch, parallel framework, Skill tree, MCTS/RL default or Wiki
edit exists.

Falsifier: if the evidence check accepts a missing or docs-only record, a
mismatching hash, a stage log with no live attempt, or a formal stage whose
commit/tool hash differs from the freeze; if the test command still collects
the Wiki; if the freeze is taken on a dirty tree or omits its tool content; if
a lineage arm skips a required replay; if a formal stage precedes the freeze or
a bound file changes after it; if the vLLM challenger is not derived from the
recorded experiment; if a measured family is not rerun or a duel pair is
missing/mismatched; if the unseen family was previously used or enters
selection/duel; if the test result is only a template A/A; if v14-v19 evidence
or the Wiki is edited; then Revise or Reject v20.

## Non-goals

No new evaluation repository; no per-operator Skill tree; no default MCTS/RL;
no second workflow or Candidate database; no operator/shape/library branch in
KDA core; no promotion on a mean speedup; no agent-authored evaluator across
arms; no gate widening; no editing v14-v19 evidence or the Wiki.

## Implementation order

1. Write this plan (done before implementation).
2. Implement the evidence module/CLI, the freeze writer and tool binding, the
   replay policy, the pytest boundary and the tests; run the full suite.
3. Create the v20 workspaces/packages from the v19 ones; run the vLLM
   challenger development experiment with raw boost-clock evidence, record the
   checked ledger and derive the challenger; run the fifth-library development
   pretests.
4. Build the two arms of every measured family, write the final manifest with
   the lineage hashes, commit, freeze, and check the freeze.
5. Run the formal measured rounds and duels after the freeze; check the
   lineage and guard evidence; write selection; run the unseen test after
   selection.
6. Collect and check the campaign evidence; run the negative controls; write
   `docs/evidence/rsi-v20/`, the metax-eval campaign evidence and the Wiki
   handoff; append the result and the verdict here.

## C500 campaign result

The campaign was executed as `rsi-v20-continuous`: manifest
`be39882de71129bce6c49286b61be1a3562610e3e5b46163747a803fe7eb970c`, split `de58e7827981228c85f06eb2007afe000d5c82973d6d0f4204bd35a3b149b9bb`, preflight
`6c8de6e3fa2b3712f4817d50be999b13983ca724d615653d4ab5e0a4b82de293`, freeze `2026-12-06T01:57:02.877367+00:00` record
`6d7b748da742598741c39a0bda93e797d684aee961fb11cc8932950ac36ea608`, campaign code `0041c30a8a8e1a7f9431725d33a84d55e3ffdf41`, Wiki commit
`a732292396d61d1dadf14d689c6c5b0d40a05a8b`. The unit suite is green (308 tests). The freeze names a clean checkout and the measured tool content (`tool_sha256 712d69c22b188548b6a75adb315de736af7c531af82015afbdeefa9f6aa67032`); every formal stage's
provenance names the same commit and tool hash, and the `campaign-evidence` check passes on the live
`campaign-v20/` directory.

### Campaign evidence integrity

The live directory is self-contained: `stage-log.jsonl` is the exact
concatenation of `ledgers/*.jsonl` (checked byte for byte), every required
record exists there, and the freeze/preflight/lineage/selection/test-decision
hashes in `verification.json` match the live files. The check fails a missing
record, a docs-only copy, a hand-edited log, a stage-log line with no live
attempt and a formal stage from a different commit/tool hash. The v19 gaps are
`issues.jsonl`: the missing live stage log, the post-freeze `source_files` fix,
the pytest collection boundary, the helper replay policy and the mcoplib
replay cost. A new v20 finding is
`build-v20-mctlass-nondeterminism`: the mctlass cucc toolchain produced
multiple binaries for one source hash and command (326904b2..., 51648099...,
f8c1681d..., and 1ef228b5.../1a15fd87... in the run_002 retries). The formal
builds keep the pre/post identity check, declare the replay `not_required`
with that reason, and preserve every attempt; the frozen lineage binary was
reproduced by retrying (run_001 first retry, run_002 sixth retry). The
mcoplib/mctlass expensive-toolchain policy remains `idle_rebuild: optional`;
the cheap families replay.

### Measured families and campaign duels

**mctlass** (run_002 vs run_001): {'main': 1.7792, 'guard_128': 1.7441, 'guard_160': 1.457, 'guard_256': 1.2624, 'guard_512': 1.1525, 'guard_1024': 1.2938, 'held_out_768': 1.2218}

**mcoplib** (run_003 vs run_001): {'main': 1.1096, 'guard_e256_fp16': 1.1146, 'guard_e320': 1.0239, 'guard_e384': 0.9892, 'guard_e448': 0.9986}

**block-sparse** (run_002 vs run_001): {'main': 2.0729, 'large': 1.1495, 'mixed': 1.5405, 'block24': 1.6549, 'batch1': 8.1927}

**min-p** (run_002 vs run_001): {'main': 1.4349, 'bf16': 1.5654, 'small': 2.8174, 'large_batch': 1.0245, 'fp32': 1.7573}

**flashattn layer norm** (run_002 vs run_001): {'main': 1.0577, 'hidden2048': 1.0599, 'hidden4096': 1.0832, 'fp32': 1.156, 'short': 3.3968}

**vLLM silu_and_mul** (run_002 vs run_001): {'main': 1.0228, 'hidden2048': 1.0452, 'hidden4096': 1.0779, 'fp32': 0.9839, 'short': 1.0205}

| Family | Duel | wins | regressions | weighted delta | decision |
|---|---|---|---|---|---|
| mctlass | run_004 | 6 | 0 | 26.84% | candidate |
| mcoplib | run_005 | 2 | 0 | 5.49% | candidate |
| block-sparse | run_003 | 5 | 0 | 28.15% | candidate |
| min-p | run_006 | 1 | 0 | 14.69% | candidate |
| flashattn layer norm | run_007 | 0 | 0 | -0.71% | incumbent |
| vLLM silu_and_mul | run_008 | 0 | 0 | -0.49% | incumbent |


### Continuous optimization: vLLM-MetaX measured

The v19 hidden `silu_and_mul` family is measured in v20 with the v19
package/evaluator reused as `vllm-silu-and-mul-v20`. The incumbent
`candidate_001` (flat vector-grid) preserves the v19 result against the pinned
library: main 1.0262x, hidden2048 1.0530x, hidden4096 1.0820x, fp32 0.9993x, short 1.0282x. The checked experiment ledger records the vec2 arm as
`refuted` (0.29-0.46x), the persistent 512-thread grid as `refuted`
(0.975-0.992x) and the 128-thread narrow block as `inconclusive`
(0.989-0.999x); the challenger is the narrow block because it preserves the
four winning workloads within the frozen tie. The pre-registered duel is
0 wins / 0 regressions at -0.49%, decision `incumbent`; the selection keeps
`candidate_001`.

### Unseen held-out family: TileKernels-Metax batched transpose

The fifth library is TileKernels-Metax at `0266ab7`
(`tile_kernels/transpose/batched_transpose_kernel.py`, `batched_transpose`).
No prior KDA task, package, ledger or run used TileKernels-Metax or a batched
transpose; it is absent from the selection and every duel and ran only after
`selection.json`. The candidate `candidate_002` keeps the library tile size and
4x4 register block but replaces the padded shared tile with an XOR-swizzled
tile. The 64x64-tile development arm was refuted by the development benchmark
(0.84-0.89x on 16-bit). Correctness passed on 10 workloads
(5 measured + 5 edge), 5 baseline-arm cases, 5 negatives and
3 invariants.

| Workload | Baseline ms | Candidate ms | Speedup | A/A |
|---|---|---|---|---|
| main | 0.411888 | 0.389952 | 1.0563 | 0.369% |
| large | 1.666240 | 1.593600 | 1.0456 | 0.877% |
| wide | 0.405648 | 0.386464 | 1.0496 | 0.215% |
| tall | 0.410768 | 0.392032 | 1.0478 | 0.253% |
| fp32 | 0.207752 | 0.189976 | 1.0936 | 1.404% |


### Verification, caveats and handoff

`verification.json` passed: True. The checks cover the
freeze/preflight/lineage bindings, the 12 build guards, the 6 duels, the
selection and test-decision lineage, 64 paired items, the exact test workload
set, the test-after-selection order and the seven workspace boundaries; the
negative controls reject a freeze without preflight, a post-freeze tool edit, a
failed preflight, a selection lineage/run swap, a test workload in
validation, a test without selection, a duel-pair mismatch, a test-package
duel, a missing build guard, a stage-log/ledger mismatch, a formal stage from
another tool, a missing live record and a docs-only copy. `campaign-evidence`
passed on the live directory (53 stage records). `freeze-checks.jsonl`
records a passing freeze check before every formal stage (46 checks).
mcTracer and mcProfiler were not rerun;
no profiler or hardware-counter claim is made. Per-stage agent tokens are not
instrumented; `token-usage.json` records the stage attempts.

The Wiki handoff is outside the Wiki: `wiki_candidates.jsonl` has five scoped
candidates (campaign-evidence live check, freeze tool-content binding,
XOR-swizzled transpose, narrow-block gated activation, mctlass cucc
non-determinism), `query-regression.jsonl` has nine queries including the new
TileKernels family, and the five query failures (flashattn, block-sparse,
mctlass, build reproducibility, campaign evidence) are in `WIKI_ISSUES.md`
and appended to the shared `round-kda-v8-ab/WIKI_ISSUES.md`. No Wiki page,
schema or index was edited.

### Verdict and falsifier

**Keep the KDA change.** The campaign-evidence check is generic (record
names and hash fields, no operator/library/shape branch), fails a missing live
record, a docs-only copy, a stage-log/ledger mismatch, a hand-edited log and any
formal stage whose commit/tool hash differs from the freeze; the live directory is
self-contained; the pytest command collects only the KDA suite; the freeze names a
clean commit and the measured tool content; the helper replay policy is explicit
while the lineage arms stay under the declared policy; and the suite is green
(308 tests).

**Keep the measured vLLM family and the incumbent.** The v19 flat
vector-grid result is preserved on the four winning workloads and the fp32 tie;
the vec2 and persistent-grid hypotheses are refuted, the narrow-block challenger
ties within 1.1% and the pre-registered duel keeps the incumbent. No improvement is
claimed on a tie.

**Observed for the fifth-library test.** The TileKernels-Metax batched
transpose candidate is novel, correct and wins all five formal held-out
workloads (1.046-1.094x, every A/A below 1.5%); it is the transfer
observation, not a promotion and not a selection input.

Falsifier: if the evidence check accepts a missing or docs-only record, a
mismatching hash, a stage log with no live attempt, or a formal stage whose
commit/tool hash differs from the freeze; if the test command still collects
the Wiki; if the freeze is taken on a dirty tree or omits its tool content; if
a lineage arm skips a required replay; if a formal stage precedes the freeze or
a bound file changes after it; if the vLLM challenger is not derived from the
recorded experiment; if a measured family is not rerun or a duel pair is
missing/mismatched; if the unseen family was previously used or enters
selection/duel; if the test result is only a template A/A; if v14-v19 evidence
or the Wiki is edited; then Revise or Reject v20.

