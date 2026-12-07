# Checklist: recovery

Use when a stage fails or the evidence does not match the claim. Keep the
failed attempt; never rewrite it into a success.

- [ ] Preserve the attempt: declare failing documents with `--expect-json` so
      they are copied under `attempts/attempt_NNN/declared/`, and keep
      `attempts.jsonl`. Do not delete a failed log by hand.
- [ ] Classify the failure before changing code: environment/probe, build,
      correctness, benchmark, profile/diagnosis, or harness/evaluator. Fix the
      class you observed, not a guess.
- [ ] A correctness failure never promotes a candidate; a benchmark on a
      different binary is invalid; profiling failure is not kernel failure.
- [ ] Retry with the same frozen floor, tolerance and A/A threshold. If a
      frozen value is wrong, write a new plan version and the reason; never
      silently widen a gate.
- [ ] Record the exact blocker in `STATUS.md` and `KDA_ISSUES.md` as it
      occurs. Past `blocker_min` (default 20 min), stop with the best evidence
      instead of burning the budget.
- [ ] Mark a failed or dirty attempt non-positive in the ledger. Never cite it
      as formal evidence or mix it into a mean.
- [ ] After a rebuild, re-run validate before benchmark; after a new
      evaluator/task hash, stop and record a new binding rather than editing
      a bound file.
