# RSI v13 evidence index

Campaign `rsi-v13-generalization`, manifest
`4c8de379834608bc544272677efcb20be93a2ca8eb5850bad603343435fe49c3`,
split `5040c8990c0110118426cfffdbda293d2ae3d4d1282067b75f30d7dc2946f478`,
KDA commit `d7d6ee2` (code), 189 unit tests. The campaign lives at
`metax-eval/round-cont-opt/campaign-v13/`; the workspaces are under
`metax-tasks/v13/` (outside this repository).

## Measured families

- `package-mctlass.json`, `task-mctlass.yaml` — mctlass dense GEMM v13
  package (7 workloads incl. held-out shape; 7/7 correctness; GPU 2).
- `package-mcoplib.json`, `task-mcoplib.yaml` — mcoplib fused-MoE gate v13
  package (5 benchmark workloads + 4 correctness-only edge cases; 9/9
  correctness; GPU 1).
- `ledger-mctlass.jsonl`, `ledger-mcoplib.jsonl` — attempt ledgers. The final
  campaign-hash entries are 9/9 each with `agent_commit=d7d6ee2`,
  `agent_dirty=false`; earlier fixture attempts and the one mcoplib
  campaign-check failure are preserved but are not positive evidence.
- `run-mctlass.json`, `run-mcoplib.json` — final stage exit codes/durations.

## Unseen test family

- `package-softmax.json`, `task-softmax.yaml`,
  `ledger-softmax.jsonl` — softmax masked fp32 v13 package. It is test-role
  only and was run after the measured selection; 5 benchmark workloads and 13
  correctness cases (the correctness extras are same-family and not
  selection).
- `run-softmax.json` — final test stages.

## Campaign records

- `campaign.yaml` — frozen manifest: 2 measured families, 1 test family, 17
  workloads, 24 paired items, MDE 3.0%, K=1/paired-item route.
- `workspace-*-manifest.json` — frozen workspace baselines for the allowlist.
- `selection.json`, `decisions.jsonl` — measured-family selection. The
  selection used the A/A-adjusted paired log-speedup plus the pre-registered
  guard weights; the test family was not used.
- `paired-stats.json` — 24 A/A-adjusted paired items, pooled and per-family.
- `experience.jsonl` — append-only experience records (automatic stage records
  plus one benchmark summary per family with `target_kernel_executed`).
- `issues.jsonl` — two fixture/campaign findings: mcoplib build cache outside
  the allowlist, and test-role correctness extras treated as leakage.
- `verification.json` — round/duel/ledger summaries, workspace and benchmark
  checks, test-family result and all negative controls.
- `negative-controls.txt` — check-only negative control results.

## Headline results

| Family | run_001 | run_002 | run_003 | Selection |
|---|---|---|---|---|
| mctlass | 1.0014x | candidate_001 1.5995x | candidate_002 1.1405x | candidate_001 |
| mcoplib | 1.0000x | candidate_001 0.9980x | candidate_002 1.1097x | candidate_002 |
| softmax (test) | — | candidate_001 3.0991x | — | not used for selection |

All benchmark checks pass; clocks 1125/1125 MHz; correctness passes on every
round; the mctlass legacy A/A max is 0.302%, the mcoplib 0.082%, the softmax
0.225% (frozen gate 3.0%). The mctlass v13 candidate_001 binary differs from
the v12 binary despite the same source hash; the v13 campaign is a fixture,
not a v12 performance comparison.

Paired 24-item A/A-adjusted CI: 1.2042 [1.1122, 1.3037] pooled (descriptive);
mctlass 1.3555 [1.2376, 1.4846]; mcoplib 1.0203 [0.9868, 1.0548]. The
mctlass selection is MDE-positive; the mcoplib selection is descriptive (its
CI includes 1). The softmax test is a held-out-family observation, not a
selection input.
