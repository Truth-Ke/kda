# RSI v23 Wiki issues (outside the Wiki)

Appended by campaign `rsi-v23-continuous` (KDA v23). No Wiki page, schema or index was edited. Queries ran against the user-chosen Wiki working tree at commit `639db7fd4daf4272faee66173cb46191e4f65137` plus 81 uncommitted paths (`wiki-state.json`), not the older `a732292` snapshot. The regression is `campaign-v23/query-regression.jsonl` (10 queries, including the new gpuBenchmark cross family and the retrieval-evidence query).

## mcflashinfer-block-sparse-offsets: miss

- query: `block sparse attention offsets`
- returned: `['pattern-int-overflow', 'api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-paged-attention', 'kernel-flashmla']`
- expected: `['kernel-block-sparse']`
- actual: top three `['pattern-int-overflow', 'api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog']`; no expected page is in the top ten.
- impact: the measured family used the pinned repository source and its own offsets contract; the Wiki routes an agent to generic MMA and paged attention pages instead of a block-sparse offsets page.
- evidence: `campaign-v23/query-regression.jsonl`, `query.py 'block sparse attention offsets' --chip c500 --limit 10 --json`

## flashattn-layer-norm: miss

- query: `flashattn layer norm forward`
- returned: `['technique-wave-reduction', 'commit-tileops-metax-987134ed35cf', 'api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', 'api-mctlass-cute-layer']`
- expected: `['kernel-layer-norm', 'repo-flashattn-readme']`
- actual: top three `['technique-wave-reduction', 'commit-tileops-metax-987134ed35cf', 'api-mctlass-ex-hc-prenorm-gemm']`; `kernel-rmsnorm` is a different operator and no layer-norm page is returned.
- impact: the measured family used the pinned flashattn source; the Wiki has no layer-norm kernel page and returns wave-reduction and RMSNorm pages, so an agent must fall back to the library source.
- evidence: `campaign-v23/query-regression.jsonl`, `query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json`

## kda-retrieval-experience: miss

- query: `wiki query retrieval evidence miss wrong page`
- returned: `['kernel-paged-attention', 'kernel-kv-cache', 'pattern-silent-wrong-answer', 'template-mcflashinfer-batch-decode', 'pattern-int-overflow']`
- expected: `['prompt-retrieval-checklist']`
- actual: top three `['kernel-paged-attention', 'kernel-kv-cache', 'pattern-silent-wrong-answer']`; no retrieval or experience page exists; this is a knowledge gap for the agent-facing workflow.
- impact: the KDA now enforces retrieval evidence in the experience record, but the Wiki has no page describing the retrieval checklist, the experience fields or how a miss/wrong hit is recorded; the query returns attention and silent-wrong-answer pages.
- evidence: `campaign-v23/query-regression.jsonl`, `query.py 'wiki query retrieval evidence miss wrong page' --chip c500 --limit 10 --json`

## gpubenchmark-cross: hit, but no cross-product page

- query: `gpuBenchmark cross product vector`
- returned: `['api-mctlass-public-transform', 'technique-vectorized-loads', 'pattern-vector-access-boundary-fault', 'technique-topk-aligned-vectorization', 'api-mctlass-reduction']`
- expected: `['technique-vectorized-loads', 'pattern-memory-bound']`
- actual: top three `['api-mctlass-public-transform', 'technique-vectorized-loads', 'pattern-vector-access-boundary-fault']`; the expected technique is rank 2, so the query is a hit, but no cross-product operator contract, 3-float row-stream note or C500 benchmark exists.
- impact: the eighth-library test used the pinned repository source directly; the Wiki gives the vectorization technique but not the operator contract or the measured refutation of wider mappings.
- evidence: `campaign-v23/query-regression.jsonl`, `query.py 'gpuBenchmark cross product vector' --chip c500 --limit 10 --json`

## Freshness caveat

The Wiki is a working tree with 81 uncommitted paths. The regression records `wiki_commit` and `wiki_dirty_files` on every line; the results are bound to that working-tree state, not to the commit alone.

