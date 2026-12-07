# Checklist: diagnosis

Use after correctness passes and before another optimization attempt. A
profiling failure is an environment limitation, not a kernel failure.

- [ ] Run `kda.py profile` around the actual runner command and keep every
      raw file under the profile output directory.
- [ ] Record `observed` metrics only: each entry names the tool (`mx-smi`,
      `mctracer` or `mxprof`) and an existing raw artifact under the profile
      directory. Clock, event and utilization values are observations; speedup
      arithmetic belongs in the benchmark document.
- [ ] Write `hypothesis` as still-unverified; never move an estimate into
      `observed`.
- [ ] Write `next_experiments` so each entry names a distinct candidate cause
      and what result would distinguish it. An experiment that cannot change
      the hypothesis is not diagnostic.
- [ ] Do not use NCU counter names or thresholds as MACA observations, and do
      not invent a roofline denominator. A roofline needs an explicit measured
      denominator and its raw artifact.
- [ ] Validate the record with `kda.py check-diagnosis
      --diagnosis ... --profile-dir ...`; keep `diagnosis_check.json` and its
      path as evidence.
- [ ] If the tool is missing or unreachable, record `manual_required`,
      `unavailable` or `failed` exactly. Never fabricate a metric.
- [ ] Re-run the benchmark only after the diagnosis is recorded; a profile
      does not replace a correctness or benchmark gate.

## Unseen-test transfer diagnosis

The test decision must carry a `transfer_diagnosis`; both checks reject a
result without it.

- [ ] `family`, `candidate`, `baseline` name the declared test family and arms.
- [ ] `workloads` covers every declared test workload with the benchmark's
      `baseline_ms`, `candidate_ms` and `delta_pct = (baseline_ms -
      candidate_ms) / baseline_ms * 100`.
- [ ] `likely_cause` and `missing_technique` explain the result, not a roofline.
- [ ] `evidence_refs` needs the test's own `raw_benchmark` (absolute
      `benchmark.json`) and only page ids a Wiki query returned; both re-read.
- [ ] `next_experiment` names `candidate_cause`, `change`, `distinguishing_result`.
