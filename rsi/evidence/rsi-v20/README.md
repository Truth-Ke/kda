# RSI v20 evidence index

Campaign `rsi-v20-continuous`. The live campaign is at
`metax-eval/round-cont-opt/campaign-v20/`; the workspaces are under
`metax-tasks/v20/` (outside this repository).

The v20 KDA change is campaign-evidence integrity: the live campaign
directory is collected from its run ledgers and checked as a whole
(`campaign-evidence`), the freeze names a clean commit and the measured tool
content (`campaign-freeze`), the build guard declares its replay policy, and
the pytest collection boundary is pinned to `tests/`. The v19 preflight,
freeze, lineage and duel gates are unchanged.

## Files

- `campaign.yaml` — the frozen manifest (7 packages, 32 measured + 5 test
  workloads, 6 duel pairs, 12 lineage records, 64 paired items, policy).
- `campaign-provisional.yaml` — the pre-freeze manifest used for the vLLM
  development arms (it has no lineage records).
- `preflight-inputs.json`, `campaign-preflight.json` — the preflight on the
  development correctness/benchmark/duel artifacts.
- `preflight-vllm-ledger.jsonl` — the pre-freeze vLLM development attempt
  records, preserved separately from the formal campaign ledger.
- `lineage-inputs.json`, `campaign-lineage.json` — the lineage and build
  guard evidence check against the formal build manifests.
- `campaign-freeze.json`, `freeze-checks.jsonl` — the freeze and the
  per-stage freeze checks.
- `campaign-evidence.json`, `stage-log.jsonl` — the live-directory collector
  and its check; the stage log is the live ledger concatenation.
- `experiments.jsonl`, `experiments_check.json` — the checked vLLM
  experiments (vec2 refuted, persistent grid refuted, narrow-block
  inconclusive).
- `selection.json`, `decisions.jsonl`, `test-decision.json` — the measured
  selection, the decision ledger and the held-out test decision.
- `verification.json` — the verification checks and negative controls.
- `issues.jsonl` — the v19 evidence gaps and the v20 mctlass build finding.
- `query-regression.jsonl`, `wiki_candidates.jsonl`, `WIKI_ISSUES.md`,
  `token-usage.json` — the Wiki handoff.
- `summary.json` — this index with source/copy hashes.
