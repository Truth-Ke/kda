# RSI v18 evidence index

Campaign `rsi-v18-continuous`. The live campaign is at
`metax-eval/round-cont-opt/campaign-v18/`; the workspaces are under
`metax-tasks/v18/` (outside this repository).

The v18 KDA change is the explicit candidate lineage: a `candidate_lineage`
record binds each measured arm's package-local id, family-lineage id,
incumbent id, formal run id and source/binary hashes. The selection, duel
pairs, test decision and a build-manifest evidence check reject a mismatched
id, run or hash; the freeze binds the canonical lineage hash. The v17
pre-freeze campaign preflight is unchanged and still required.

## Files

- `campaign.yaml` — the frozen manifest (packages, 27 workloads, 4 duel
  pairs, 8 lineage records, budget, policy).
- `preflight-inputs.json`, `campaign-preflight.json` — the v17 preflight on
  the formal-run-id development pretests.
- `lineage-inputs.json`, `campaign-lineage.json` — the lineage evidence check
  against the formal build manifests.
- `campaign-freeze.json`, `freeze-check.json` — the freeze and its check.
- `experiments_minp.jsonl`, `experiments_minp_check.json` — the checked min-p
  experiment ledger.
- `selection.json`, `decisions.jsonl`, `test-decision.json` — the measured
  selection, the decision ledger and the held-out test decision.
- `verification.json` — the verification and negative controls.
- `stage-log.jsonl`, `query-regression.jsonl`, `wiki_candidates.jsonl`,
  `WIKI_ISSUES.md` — the run log and the Wiki handoff.
- `summary.json` — this index with hashes.
