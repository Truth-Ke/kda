# RSI v19 evidence index

Campaign `rsi-v19-continuous`. The live campaign is at
`metax-eval/round-cont-opt/campaign-v19/`; the workspaces are under
`metax-tasks/v19/` (outside this repository).

The v19 KDA change is the build-concurrency/reproducibility guard: a formal
build refuses a contended compiler window, verifies the declared source/binary
identity against the task build manifest, and (when the toolchain is cheap)
replays the same build once and requires the same hashes, restoring the formal
artifacts on a mismatch. The lineage evidence gate checks each measured arm's
guard record under a declared policy. The v17/v18 preflight/freeze/lineage/duel
gates are unchanged.

## Files

- `campaign.yaml` — the frozen manifest (6 packages, 27 measured + 5 test
  workloads, 5 duel pairs, 10 lineage records, 54 paired items, policy).
- `preflight-inputs.json`, `campaign-preflight.json` — the v19 preflight on
  the development correctness/benchmark/duel artifacts.
- `lineage-inputs.json`, `campaign-lineage.json` — the lineage and build
  guard evidence check against the formal build manifests.
- `campaign-freeze.json`, `freeze-check.json` — the freeze and its check.
- `experiments.jsonl`, `experiments_check.json` — the checked min-p
  experiments (wave-per-row refuted, narrow-block retention supported).
- `selection.json`, `decisions.jsonl`, `test-decision.json` — the measured
  selection, the decision ledger and the held-out test decision.
- `verification.json` — the verification checks and negative controls.
- `issues.jsonl` — the v18 build outlier and the two v19 build findings.
- `stage-log.jsonl`, `query-regression.jsonl`, `wiki_candidates.jsonl`,
  `WIKI_ISSUES.md`, `token-usage.json` — the run log and the Wiki handoff.
- `summary.json` — this index with hashes.
