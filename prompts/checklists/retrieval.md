# Checklist: retrieval

Use before writing the first operator source file. The Wiki is read-only and
is queried through its own scripts, never copied into the workspace.

- [ ] Query with the operator, dtype and chip, for example
      `query.py "<operator> <dtype>" --chip c500 --compact`.
- [ ] Record the exact query and the returned page ids in `docs/draft.md` and
      in the run's experience record; record misses and wrong hits, not only
      successes.
- [ ] When the run records an experience entry, a stage that makes a Wiki
      query must name at least one of `pages_hit`, `miss` or `wrong`, and
      `used` must be a subset of `pages_hit`. A stage with no query has
      nothing to evidence. (The RSI harness enforces this on append and in
      campaign evidence; see `rsi/README.md`.)
- [ ] If an operator template matches, record its id as a reference; if none
      matches, record the archetype card you used and build the harness from
      this contract. A novel design is valid.
- [ ] Do not copy Wiki prose, schema or code indices into the task workspace;
      cite the page id and use `get_code.py` for code.
- [ ] Label NVIDIA-specific content as comparative; it is not a MetaX fact.
- [ ] Never edit the Wiki, its reindex or another knowledge base from a task.
