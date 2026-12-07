# RSI v12 evidence index

- `package.json`, `task.yaml` — harness-owned v12 package manifest and frozen
  contract. The task package lives at
  `metax-eval/round-cont-opt/packages/mctlass-dense-gemm-v12`; the contract
  carries the pre-registered promotion policy (`lambda`, `tie_pct`,
  `broken_fraction_max`, `min_official_workloads`, guard weights).
- `external-attempts.jsonl` — 13 formal attempt records: build/validate/
  benchmark x 3 (run_001..003), the all-arm build (run_004), the failed first
  duel attempt (run_004 attempt 1), the successful duel (run_004 attempt 2)
  and the candidate_002-vs-candidate_001 duel (run_005). Each record has
  `run_id`, `formal`, package/task/held-out/per-file evaluator hashes and the
  provenance record; successful benchmarks also carry the benchmark check.
- `workspace-manifest.json` — frozen workspace baseline for the allowlist.
- `duel-run_004.json`, `duel-run_005.json` — formal duel documents; the first
  decides candidate_001 over baseline, the second keeps candidate_001 over
  candidate_002.
- `verification.json` — round/duel metrics, external ledger summary, failed
  attempt, check-only results and all negative controls.
- `run.json` — stage exit codes/durations, the preserved failed attempt and
  the two duel reruns; total stage wall 99.4 s. Tokens are not instrumented.
- `negative-controls.txt` — check-only negative controls (all exit 5).
- `task-STATUS.md`, `task-candidates.jsonl` — the v12 workspace's round/duel
  summary and candidate decisions, both citing the formal duel documents.

Package hash history: the first formal rounds and the all-arm build used
manifest `9da24d9c…`; the successful duels used `46746560…` after the fixture
`eval/duel.sh` log-name fix (`b958d5f4…` → `3ae02e7d…`). `task.yaml`
(`6f762780…`), held-out (`3f647f6d…`) and every other evaluator file are
byte-identical across the two manifests; `verification.json` carries the
machine-readable per-file comparison. The failed attempt used the earlier
manifest and is preserved, not cited as positive evidence.

The task workspace
`metax-tasks/cont-opt-mctlass/dense-gemm-v12` holds the per-round
`runs/run_00{1..5}/` evidence, the raw duel windows and the final
`benchmark.csv`. No evaluator or held-out source is copied into KDA. The
same-task run is a regression check for the v12 mechanism, not evidence of
cross-operator generalization.
