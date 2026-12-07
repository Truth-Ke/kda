# Checklist: benchmark

Use before declaring a benchmark run valid. The numbers are evidence; the
gates are frozen before the baseline.

- [ ] The candidate's `correctness.json` passes and `benchmark.json` names the
      same `source_sha256` and `binary_sha256`; a rebuild requires a new
      validate run.
- [ ] The per-workload `aa_threshold_pct` was written in `docs/plan.md` before
      the baseline and is unchanged in every later run.
- [ ] Each raw window is at least the frozen `--window-floor-ms` (2-4 ms for a
      launch-bound 3% gate); `window_ms` and `baseline_window_ms` are present
      for both arms.
- [ ] One shared `burst` is used for both arms and is at least
      `max(burst_candidate_min, burst_baseline_min)`; both arms were re-timed
      with it.
- [ ] The XCORE clock was sampled after warm-up and again while warm; both
      timed-region readings are boost and within 10%, or the run is re-timed.
- [ ] ABBA groups are complete; measured A/A is within the declared threshold.
      An A/A failure invalidates the run; never widen the gate.
- [ ] Compile, JIT, allocation and initialization are outside the timed
      region; the baseline and candidate run in one process and one binary.
- [ ] `benchmark.json` and `benchmark.csv` carry only formal runs; development
      runs stay under `run_dev*`.
- [ ] `--check-benchmark` passed and `evidence_check.json` is present.
