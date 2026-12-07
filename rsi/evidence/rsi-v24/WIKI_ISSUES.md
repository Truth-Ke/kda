# RSI v24 Wiki issues (outside the Wiki)

Appended by campaign `rsi-v24-continuous` (KDA v24). No Wiki page, schema or index was edited. Queries ran against the user-chosen Wiki working tree at commit `639db7fd4daf4272faee66173cb46191e4f65137` plus 81 uncommitted paths (`wiki-state.json`), not the older `a732292` snapshot. The regression is `campaign-v24/query-regression.jsonl` (10 queries, including the new maca-samples vector-add family and the retrieval-evidence query).

## mcflashinfer-block-sparse-offsets: miss

- query: `block sparse attention offsets`
- returned: `['pattern-int-overflow', 'api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog', 'kernel-paged-attention', 'kernel-flashmla']`
- expected: `['kernel-block-sparse']`
- actual: top three `['pattern-int-overflow', 'api-mctlass-threadblock-mma', 'api-mctlass-threadblock-catalog']`; no expected page is in the top ten.
- impact: the measured family used the pinned repository source and its own offsets contract; the Wiki routes an agent to generic MMA and paged attention pages instead of a block-sparse offsets page.
- evidence: `campaign-v24/query-regression.jsonl`, `query.py 'block sparse attention offsets' --chip c500 --limit 10 --json`

## flashattn-layer-norm: miss

- query: `flashattn layer norm forward`
- returned: `['technique-wave-reduction', 'commit-tileops-metax-987134ed35cf', 'api-mctlass-ex-hc-prenorm-gemm', 'kernel-rmsnorm', 'api-mctlass-cute-layer']`
- expected: `['kernel-layer-norm', 'repo-flashattn-readme']`
- actual: top three `['technique-wave-reduction', 'commit-tileops-metax-987134ed35cf', 'api-mctlass-ex-hc-prenorm-gemm']`; `kernel-rmsnorm` is a different operator and no layer-norm page is returned.
- impact: the measured family used the pinned flashattn source; the Wiki has no layer-norm kernel page and returns wave-reduction and RMSNorm pages, so an agent must fall back to the library source.
- evidence: `campaign-v24/query-regression.jsonl`, `query.py 'flashattn layer norm forward' --chip c500 --limit 10 --json`

## kda-retrieval: miss

- query: `retrieval experience pages hit used`
- returned: `['api-mctlass-ex-fused-moe', 'kernel-rmsnorm', 'doc-mcoplib-dsv3-dense-gemms', 'doc-mcoplib-operator-manual', 'kernel-flashmla']`
- expected: `['prompt-retrieval-checklist']`
- actual: top three `['api-mctlass-ex-fused-moe', 'kernel-rmsnorm', 'doc-mcoplib-dsv3-dense-gemms']`; no retrieval, experience or transfer-diagnosis page exists; this is a knowledge gap for the agent-facing workflow.
- impact: the KDA enforces retrieval evidence in the experience record and a transfer diagnosis in the test decision, but the Wiki has no page describing the retrieval checklist, the experience fields or the diagnosis record; the query returns unrelated operator pages.
- evidence: `campaign-v24/query-regression.jsonl`, `query.py 'retrieval experience pages hit used' --chip c500 --limit 10 --json`

## maca-samples-vector-add: hit at rank 5, but no operator page

- query: `maca-samples vector add float4 bandwidth`
- returned: `['exp-c500-mctriton-vector-add-matmul', 'kernel-rmsnorm', 'pattern-vector-access-boundary-fault', 'technique-topk-aligned-vectorization', 'technique-vectorized-loads']`
- expected: `['technique-vectorized-loads', 'pattern-memory-bound']`
- actual: top three `['exp-c500-mctriton-vector-add-matmul', 'kernel-rmsnorm', 'pattern-vector-access-boundary-fault']`; `technique-vectorized-loads` is returned at rank 5, so the query is a hit, but no maca-samples vector-add operator contract, 1-D alignment note or C500 benchmark exists.
- impact: the ninth-library test used the pinned repository source directly; the Wiki gives the vectorization technique and the memory-bound pattern but not the operator contract or the measured transfer.
- evidence: `campaign-v24/query-regression.jsonl`, `query.py 'maca-samples vector add float4 bandwidth' --chip c500 --limit 10 --json`

## Freshness caveat

The Wiki is a working tree with 81 uncommitted paths. The regression records `wiki_commit` and `wiki_dirty_files` on every line; the results are bound to that working-tree state, not to the commit alone.

