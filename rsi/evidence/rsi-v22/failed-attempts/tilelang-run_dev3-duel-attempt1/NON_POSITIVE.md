# Non-positive development attempt

The first tilelang-topk run_dev3 duel attempt exited 1 before running the
benchmark: the copied duel.sh workload builder had a duplicated `print(`
during adaptation. The round is invalid and was never timed. The fixed
attempt 2 is the development duel bound by the preflight; this directory is
kept so the failure is auditable and is not counted as evidence.
