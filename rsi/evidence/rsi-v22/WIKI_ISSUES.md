# RSI v22 Wiki issues (outside the Wiki)

Appended by campaign `rsi-v22-continuous` (KDA v22). No Wiki page, schema or
index was edited. Queries were run against the user-chosen Wiki working tree
at commit `639db7fd4daf4272faee66173cb46191e4f65137` plus 81 uncommitted
paths (`wiki-state.json`), not the older `a732292` snapshot. The regression is
`campaign-v22/query-regression.jsonl` (10 queries, including the new
mcTriton-Metax dropout family).

## Resolved by the latest Wiki (not an issue)

- `mctlass dense gemm`: hit. `kernel-dense-gemm` is rank 3, after
  `api-mctlass-example-dense-gemm` and the new
  `template-mctlass-dense-gemm`. The earlier snapshot returned
  `kernel-dense-gemm` at rank 10.
- `cucc build determinism reproducibility`: hit. `pattern-build-reproducibility`
  is rank 1 and `lang-mxcc` is rank 5 (the earlier snapshot missed).
- `tilekernels batched transpose`: hit. `technique-swizzling` is rank 2 and
  `kernel-transpose` is rank 1.

## mcflashinfer-block-sparse-offsets: miss (persists)

- query: `block sparse attention offsets`
- returned: `['pattern-int-overflow', 'api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-paged-attention', 'kernel-flashmla', ...]`
- expected: `['kernel-block-sparse']`
- actual: no expected page in the top ten; the first block/attention page is
  `kernel-paged-attention` at rank 4.
- impact: the measured family used the pinned repository source and its own
  offsets contract; the Wiki does not route an agent to a block-sparse
  offsets page, and no such page exists.
- evidence: `campaign-v22/query-regression.jsonl`, `query.py 'block sparse attention offsets' --chip c500 --limit 10 --json`

## flashattn-layer-norm: wrong top-3 (persists)

- query: `flashattn layer norm forward`
- returned: `['technique-wave-reduction', 'commit-tileops-metax-987134ed35cf', 'api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', ...]`
- expected: `['kernel-layer-norm', 'repo-flashattn-readme']`
- actual: `repo-flashattn-readme` is returned at rank 10; no
  `kernel-layer-norm` page is returned. `kernel-rmsnorm` (rank 4) is a
  different operator.
- impact: the measured family used the pinned flashattn source; the Wiki does
  not route an agent to a layer-norm family page.
- evidence: `campaign-v22/query-regression.jsonl`, `query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json`

## mcTriton-Metax dropout: hit, but no dropout page exists

- query: `mctriton dropout tutorial kernel`
- returned: `['api-mctlass-gemm-kernel-catalog', 'kernel-dense-gemm', 'lang-mctriton', 'pattern-arch-gated-kernel', ...]`
- expected: `['lang-mctriton']`
- actual: `lang-mctriton` is rank 3, so the query is a hit, but the top two
  results are unrelated mctlass GEMM pages and no dropout operator page,
  vectorization note or C500 benchmark exists.
- impact: the seventh-library test used the pinned tutorial directly; the Wiki
  has mcTriton language guidance but no dropout operator contract. This is a
  knowledge gap rather than a ranking failure.
- evidence: `campaign-v22/query-regression.jsonl`, `query.py 'mctriton dropout tutorial kernel' --chip c500 --limit 10 --json`

## Freshness caveat

The Wiki is a working tree with 81 uncommitted paths. The regression records
`wiki_commit` and `wiki_dirty_files` on every line; the results are bound to
that working-tree state, not to the commit alone.
