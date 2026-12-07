# RSI v11 evidence index

- `package.json` — harness-owned evaluator package manifest (task.yaml,
  reference/validate/benchmark, held-out hashes; package id
  `mctlass-dense-gemm-v11`).
- `external-attempts.jsonl` — 9 formal attempt records (build/validate/
  benchmark x 3), each with package id, evaluator hash, device, correctness
  gate and benchmark check; `agent_commit=847293e`, `agent_dirty=false`.
- `workspace-manifest.json` — the frozen workspace baseline used by the
  mechanical allowlist.
- `task-STATUS.md`, `task-KDA_ISSUES.md` — the task agent's per-round KDA
  observations and the v11 issue log.
- `negative-controls.txt` — C500 host checks: frozen `abba_groups` mismatch
  (exit 5), failing `--require-correctness` (exit 5), package evaluator hash
  mutation (exit 2).

The task workspace (`metax-tasks/cont-opt-mctlass/dense-gemm-v11`) holds the
per-round `runs/run_00{1,2,3}/` evidence, the held-out correctness/benchmark
rows and the final `benchmark.csv`; the package lives at
`metax-eval/round-cont-opt/packages/mctlass-dense-gemm`. No held-out or
evaluator source is copied into KDA.
