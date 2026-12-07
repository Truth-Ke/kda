# Checklist: task modeling

Use before writing a kernel. The output is `task.yaml` plus `docs/draft.md`;
`docs/plan.md` becomes executable only after the model is frozen.

- [ ] State the user-facing objective and the operator semantics in one
      paragraph; the reference must implement the same clauses.
- [ ] Record the exact inputs/outputs: shape, dtype, layout, strides,
      alignment, alias rules and divisibility constraints.
- [ ] Pick the baseline class honestly (`simt-reference`, `library-baseline`,
      `tuned-library`) and record its exact source and command. A weak
      baseline is allowed only when labeled.
- [ ] Choose the tolerance basis from dtype, accumulation and the baseline's
      observed error distribution. Write it down before any candidate timing;
      never widen it silently.
- [ ] Size at least one negative to exceed the tolerance at the main workload
      scale, and state invariants (inputs unchanged, repeat calls bit-equal).
- [ ] List workloads covering small, typical, large, non-aligned and tail
      shapes; mark guard and held-out workloads.
- [ ] Declare the benchmark method, per-workload A/A threshold, window floor
      and the evidence paths before the baseline run.
- [ ] Fill the stop conditions (`time_budget_min`, `blocker_min`,
      `on_blocker`).
- [ ] Any remaining `<fill>` blocks timing. Do not guess a tolerance, a
      baseline class or a device identity.
